"""Orchestrate independent consumer builds for the CI qualification gate.

The CLI in scripts/test_packaged_consumer.py calls this runner for each case.
Use packaged_consumer_archive to inspect the crate and render fixture manifests.
Check configuration and lockfiles with packaged_consumer_sources, run Cargo
through packaged_consumer_process and validate normal trees with
packaged_consumer_checks before accepting the named tests."""

from __future__ import annotations

from packaged_consumer_archive import inspect_archive, render_manifest
from packaged_consumer_sources import check_configuration, classify_sources
import re
import shlex
import shutil
import subprocess
import tarfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from packaged_consumer_process import ProcessOutput, ProcessRequest, run_bounded

from packaged_consumer_checks import (
    MAX_LOG_BYTES,
    CaseSpec,
    QualificationError,
    bounded,
    parse_tree,
    verify_tree,
)


def _log_text(
    argv: list[str], cwd: Path, result: subprocess.CompletedProcess[str]
) -> str:
    """Format a bounded diagnostic record for one command."""
    return (
        f"command: {shlex.join(argv)}\n"
        f"cwd: {cwd}\n"
        f"status: {result.returncode}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}\n"
    )


@dataclass(frozen=True)
class CargoRunner:
    """Run commands in a fixed directory and injected environment.

    Parameters
    ----------
    command : list[str]
        Executable and leading arguments used for each command.
    cwd : pathlib.Path
        Directory in which every child process starts.
    env : dict[str, str]
        Complete environment passed to each child process.
    """

    command: list[str]
    cwd: Path
    env: dict[str, str]

    def _execute(self, args: list[str]) -> ProcessOutput:
        """Capture a bounded result without interpreting the exit status."""
        return run_bounded(ProcessRequest([*self.command, *args], self.cwd, self.env))

    def run(
        self, args: list[str], log_path: Path, label: str
    ) -> subprocess.CompletedProcess[str]:
        """Run a command and write its bounded diagnostic log.

        Parameters
        ----------
        args : list[str]
            Arguments appended to the configured command.
        log_path : pathlib.Path
            Destination for command details and retained output.
        label : str
            Human-readable operation name included in failures.

        Returns
        -------
        subprocess.CompletedProcess[str]
            Completed command with independently bounded output streams.

        Raises
        ------
        QualificationError
            If collection exceeds its byte or time limit, or the command exits
            unsuccessfully. Truncated output is never accepted as success.
        OSError
            If the process cannot start or the log cannot be created or written.
        """
        output = self._execute(args)
        _save_log(log_path, self.cwd, output)
        result = output.completed
        if output.failure is not None or result.returncode != 0:
            detail = bounded(f"{result.stdout}\n{result.stderr}", 16 * 1024)
            raise QualificationError(
                f"{label} failed with status {result.returncode} "
                f"({output.failure}); see {log_path}\n{detail}"
            )
        return result


def _save_log(path: Path, cwd: Path, output: ProcessOutput) -> None:
    """Preserve bounded evidence even for a failed process."""
    result = output.completed
    text = _log_text(result.args, cwd, result)
    text += f"\ncollection failure: {output.failure}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bounded(text, MAX_LOG_BYTES), encoding="utf-8")


@dataclass(frozen=True)
class CandidatePackage:
    """Identify an inspected archive and the evidence derived from its bytes.

    Attributes
    ----------
    archive : pathlib.Path
        Private Cargo package output.
    version : str
        Exact package version.
    name : str
        Crate name from the checkout.
    manifest : str
        Normalized manifest read from the archive.
    digest : str
        SHA-256 of the archive.
    """

    archive: Path
    version: str
    name: str
    manifest: str
    digest: str


def _package_identity(root: Path) -> tuple[str, str]:
    """Read the expected package name and version before invoking Cargo."""
    package = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))["package"]
    return package["name"], package["version"]


def _build_archive(runner: CargoRunner, diagnostics: Path) -> None:
    """Invoke Cargo in the checkout with a private target directory."""
    runner.run(
        [
            "package",
            "--locked",
            "--no-verify",
            "--allow-dirty",
            "--manifest-path",
            str(runner.cwd / "Cargo.toml"),
        ],
        diagnostics / "package.log",
        "cargo package",
    )


def package_candidate(
    runner: CargoRunner, diagnostics: Path, package_target: Path
) -> CandidatePackage:
    """Build and inspect the candidate crate archive.

    Parameters
    ----------
    runner : CargoRunner
        Checkout, launcher and base environment.
    diagnostics : pathlib.Path
        Directory receiving the Cargo package log.
    package_target : pathlib.Path
        Private, newly allocated target for this invocation.

    Returns
    -------
    CandidatePackage
        Verified archive and its provenance.

    Raises
    ------
    OSError
        If the manifest or diagnostics cannot be read or written.
    QualificationError
        If packaging fails, the archive is missing, or its contract is invalid.
    """
    name, version = _package_identity(runner.cwd)
    archive = package_target / "package" / f"{name}-{version}.crate"
    if archive.exists():
        raise QualificationError(f"refusing to reuse existing archive {archive}")
    env = {**runner.env, "CARGO_TARGET_DIR": str(package_target)}
    _build_archive(CargoRunner(runner.command, runner.cwd, env), diagnostics)
    if not archive.is_file():
        raise QualificationError(f"cargo package did not create {archive}")
    manifest, digest = inspect_archive(archive, name, version)
    return CandidatePackage(archive, version, name, manifest, digest)


@dataclass(frozen=True)
class ConsumerContext:
    """Inputs shared by independent consumer qualification cases.

    Parameters
    ----------
    repo_root : pathlib.Path
        Checkout containing the fixture templates.
    archive : pathlib.Path
        Candidate crate archive extracted separately for each case.
    version : str
        Exact candidate package version.
    name : str
        Candidate package name.
    target_dir : pathlib.Path
        Parent for separate Cargo build directories.
    diagnostics : pathlib.Path
        Parent for per-case manifests, locks, trees and command logs.
    command : list[str]
        Cargo command prefix.
    env : dict[str, str]
        Base child environment copied for each case.
    """

    repo_root: Path
    archive: Path
    version: str
    name: str
    target_dir: Path
    diagnostics: Path
    command: list[str]
    env: dict[str, str]


def _extract_and_copy(
    context: ConsumerContext, case: CaseSpec, work_root: Path
) -> tuple[Path, Path]:
    """Reject locked templates before creating either workspace directory."""
    fixture = context.repo_root / "tests" / "packaged_consumer" / case.name
    if (fixture / "Cargo.lock").exists():
        raise QualificationError(f"{case.name}: fixture must not carry a lockfile")
    case_dir = work_root / case.name
    consumer = case_dir / "consumer"
    artifact_root = case_dir / "artifact"
    artifact_root.mkdir(parents=True)
    with tarfile.open(context.archive, "r:gz") as tar:
        tar.extractall(artifact_root, filter="data")
    artifact = artifact_root / f"{context.name}-{context.version}"
    shutil.copytree(
        fixture,
        consumer,
        ignore=shutil.ignore_patterns("target", "Cargo.lock"),
    )
    return consumer, artifact


def materialize_consumer(
    context: ConsumerContext, case: CaseSpec, work_root: Path
) -> Path:
    """Materialize one independent consumer and its extracted archive.

    Parameters
    ----------
    context : ConsumerContext
        Candidate archive and fixture locations.
    case : CaseSpec
        Backend fixture to copy beside the archive.
    work_root : pathlib.Path
        Fresh temporary workspace owned by the caller.

    Returns
    -------
    pathlib.Path
        Consumer directory with a rewritten path dependency and no lockfile.

    Raises
    ------
    OSError
        If extraction or fixture materialization fails.
    QualificationError
        If a fixture unexpectedly contains a lockfile.
    """
    consumer, artifact = _extract_and_copy(context, case, work_root)
    manifest_path = consumer / "Cargo.toml"
    manifest_path.write_text(
        render_manifest(
            manifest_path.read_text(encoding="utf-8"), artifact, context.version
        ),
        encoding="utf-8",
    )
    return consumer


def qualify_case(
    context: ConsumerContext, case: CaseSpec, work_root: Path
) -> dict[str, str]:
    """Resolve, inspect and test one consumer against the candidate archive.

    Parameters
    ----------
    context : ConsumerContext
        Shared archive and command configuration.
    case : CaseSpec
        Expected backend and test identifier.
    work_root : pathlib.Path
        Temporary workspace for this case.

    Returns
    -------
    dict[str, str]
        Selected Diesel and native database library versions.

    Raises
    ------
    OSError
        If Cargo, fixture files or diagnostics cannot be accessed.
    QualificationError
        If Cargo fails, the normal tree violates its contract, or the expected
        test does not pass.
    """
    consumer = materialize_consumer(context, case, work_root)
    case_diag = context.diagnostics / case.name
    case_diag.mkdir(parents=True, exist_ok=True)
    shutil.copy2(consumer / "Cargo.toml", case_diag / "Cargo.toml")
    case_env = dict(context.env)
    case_env["CARGO_TARGET_DIR"] = str(context.target_dir / case.name)
    case_env.pop("CARGO_NET_OFFLINE", None)
    check_configuration(consumer, case_env, context.command)
    runner = CargoRunner(context.command, consumer, case_env)
    _generate_lockfile(runner, case, case_diag)
    _check_lockfile(consumer / "Cargo.lock", case, case_diag)
    tree = _normal_tree(runner, case, case_diag)
    selected = verify_tree(case, parse_tree(tree), context.version)
    _run_expected_test(runner, case, case_diag)
    selected["rustc"] = _compiler_version(runner, case_diag)
    return selected


def _generate_lockfile(runner: CargoRunner, case: CaseSpec, case_diag: Path) -> None:
    """Resolve the consumer independently before inspecting its graph."""
    runner.run(
        ["generate-lockfile"],
        case_diag / "generate-lockfile.log",
        f"{case.name}: cargo generate-lockfile",
    )


def _check_lockfile(lock: Path, case: CaseSpec, case_diag: Path) -> None:
    """Preserve sanitized evidence before rejecting an unexpected source."""
    rows, unexpected = classify_sources(lock.read_text(encoding="utf-8"), case.name)
    (case_diag / "sources.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    if unexpected:
        raise QualificationError(f"unexpected Cargo sources for {unexpected}")
    shutil.copy2(lock, case_diag / "Cargo.lock")


def _normal_tree(runner: CargoRunner, case: CaseSpec, case_diag: Path) -> str:
    """Capture only normal dependency edges for independent validation."""
    tree_result = runner.run(
        ["tree", "--locked", "--edges", "normal", "--format", "{p}|{f}"],
        case_diag / "tree.log",
        f"{case.name}: cargo tree",
    )
    (case_diag / "normal-tree.txt").write_text(tree_result.stdout, encoding="utf-8")
    return tree_result.stdout


def _compiler_version(runner: CargoRunner, case_diag: Path) -> str:
    """Let Cargo select rustc with the same launcher, config and child environment."""
    result = runner.run(
        ["rustc", "--locked", "--lib", "--", "--version"],
        case_diag / "rustc.log",
        "cargo rustc --version",
    )
    for line in result.stdout.splitlines():
        if line.startswith("rustc "):
            return line
    raise QualificationError("Cargo did not report the consumer compiler version")


def _run_expected_test(runner: CargoRunner, case: CaseSpec, case_diag: Path) -> None:
    """Require a passing named test as well as a successful Cargo exit."""
    test_result = runner.run(
        ["test", "--locked"],
        case_diag / "test.log",
        f"{case.name}: cargo test",
    )
    if not re.search(
        rf"test {re.escape(case.expected_test)} \.\.\. ok", test_result.stdout
    ):
        raise QualificationError(
            f"{case.name}: expected {case.expected_test} to pass; "
            f"see {case_diag / 'test.log'}"
        )

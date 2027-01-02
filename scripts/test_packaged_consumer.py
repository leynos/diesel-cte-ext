#!/usr/bin/env python3
"""Package diesel-cte-ext and qualify fresh resolver-2 consumers.

The script builds the exact candidate archive with ``cargo package``, extracts
it into a new temporary directory, and materializes each fixture under
``tests/packaged_consumer`` beside it. Each consumer generates its own
lockfile online, then inspects and runs its normal dependency graph with
``--locked``.

Both PostgreSQL fixtures need an explicit test database URL in
``PACKAGED_CONSUMER_POSTGRES_URL``. The runner forwards that variable to each
consumer and fails before resolution when it is missing, so an unprovisioned service cannot
produce a successful qualification.

Diagnostics, including the candidate SHA-256, selected versions, normal trees,
lockfiles, and bounded command logs, are written to ``--diagnostics-dir`` so a
continuous-integration job can upload them on success or failure.

Usage:

    PACKAGED_CONSUMER_POSTGRES_URL=postgresql://... \
        python3 scripts/test_packaged_consumer.py
        [--repo-root PATH] [--diagnostics-dir PATH] [--target-dir PATH]
        [--cargo COMMAND]
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import os
import shlex
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

from packaged_consumer_checks import (
    CASES,
    PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE,
    QualificationError,
    require_postgres_url,
)
from packaged_consumer_process import ProcessLimits, ProcessRequest, run_bounded
from packaged_consumer_runner import (
    CargoRunner,
    ConsumerContext,
    package_candidate,
    qualify_case,
)


def cargo_command(raw: str) -> list[str]:
    """Parse a Cargo command override into executable arguments.

    Parameters
    ----------
    raw : str
        Executable path or shell-style command with optional arguments.

    Returns
    -------
    list[str]
        Argument vector with an existing relative executable made absolute.

    Raises
    ------
    QualificationError
        If the command contains no arguments.
    ValueError
        If the command contains malformed shell quoting.
    """
    if Path(raw).is_file():
        return [str(Path(raw).absolute())]
    command = shlex.split(raw)
    if not command:
        raise QualificationError("the Cargo command is empty")
    if Path(command[0]).is_file():
        command[0] = str(Path(command[0]).absolute())
    return command


def _probe(request: ProcessRequest) -> str:
    """Read bounded provenance output or report why the command failed."""
    output = run_bounded(request, ProcessLimits(timeout_seconds=30))
    if output.failure or output.completed.returncode:
        reason = output.failure or f"exit {output.completed.returncode}"
        raise QualificationError(f"{request.argv[0]} probe failed: {reason}")
    return output.completed.stdout.strip()


def _version_line(command: list[str], cwd: Path, env: dict[str, str]) -> str:
    """Require a version from the selected launcher in the checkout."""
    version = _probe(ProcessRequest([*command, "--version"], cwd, env))
    if not version:
        raise QualificationError(f"{command[0]} returned no version")
    return version


def _source_tree_state(git: list[str], cwd: Path, env: dict[str, str]) -> str:
    """Describe the checkout revision and whether it has local changes."""
    revision = _probe(ProcessRequest([*git, "rev-parse", "HEAD"], cwd, env))
    if not revision:
        raise QualificationError("git returned no revision")
    status = _probe(ProcessRequest([*git, "status", "--porcelain"], cwd, env))
    return f"{revision} ({'dirty' if status else 'clean'})"


def pinned_channel(repo_root: Path) -> str | None:
    """Read the Rust toolchain channel pinned by a checkout.

    Parameters
    ----------
    repo_root : pathlib.Path
        Checkout root containing ``rust-toolchain.toml``.

    Returns
    -------
    str or None
        Declared channel, or ``None`` when the file or channel is absent.

    Raises
    ------
    OSError
        If an existing toolchain file cannot be read.
    tomllib.TOMLDecodeError
        If the toolchain file is invalid TOML.
    """
    toolchain_file = repo_root / "rust-toolchain.toml"
    if not toolchain_file.is_file():
        return None
    manifest = tomllib.loads(toolchain_file.read_text(encoding="utf-8"))
    channel = manifest.get("toolchain", {}).get("channel")
    return channel if isinstance(channel, str) and channel else None


@dataclass(frozen=True)
class CaseResult:
    """Capture one outcome before formatting it for a human reader.

    Attributes
    ----------
    name : str
        Fixture identifier.
    versions : dict[str, str]
        Selected dependencies and compiler on success.
    error : QualificationError or None
        First qualification failure, if any.
    """

    name: str
    versions: dict[str, str]
    error: QualificationError | None = None


def qualify_consumers(context: ConsumerContext) -> Iterator[CaseResult]:
    """Run independent consumers in order and stop after the first failure.

    Parameters
    ----------
    context : ConsumerContext
        Candidate and output paths shared by all cases.

    Yields
    ------
    CaseResult
        One structured outcome for each attempted consumer.

    Raises
    ------
    OSError
        If workspace, Cargo or diagnostic operations fail.
    """
    for case in CASES:
        try:
            with tempfile.TemporaryDirectory(prefix="diesel-cte-ext-consumers-") as work:
                selected = qualify_case(context, case, Path(work))
        except QualificationError as error:
            yield CaseResult(case.name, {}, error)
            return
        yield CaseResult(case.name, selected)


def _case_line(result: CaseResult) -> str:
    """Render a case result in stable package order."""
    if result.error is not None:
        return f"{result.name}: FAIL {result.error}"
    versions = ", ".join(
        f"{key}={value}" for key, value in sorted(result.versions.items())
    )
    return f"{result.name}: PASS ({versions})"


def prepare_qualification_run(
    argv: list[str] | None, cargo: str, default_repo: Path,
) -> tuple[argparse.Namespace, Path, Path, Path]:
    """Parse command-line options and allocate run-specific output paths.

    Parameters
    ----------
    argv : list[str] or None
        Optional argument vector. ``None`` reads the process command line.
    cargo : str
        Default Cargo launcher from the invocation environment.
    default_repo : pathlib.Path
        Checkout used unless overridden by the command line.

    Returns
    -------
    tuple[argparse.Namespace, pathlib.Path, pathlib.Path, pathlib.Path]
        Parsed options, resolved checkout, fresh diagnostics directory and
        Cargo target directory.

    Raises
    ------
    SystemExit
        If command-line arguments are invalid.
    OSError
        If diagnostics directories cannot be created.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=default_repo)
    parser.add_argument("--diagnostics-dir", type=Path, default=None)
    parser.add_argument("--target-dir", type=Path, default=None)
    parser.add_argument("--cargo", default=cargo)
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve()
    diagnostics = (
        args.diagnostics_dir
        or repo_root / "target" / "packaged-consumer" / "diagnostics"
    ).resolve()
    target_dir = (
        args.target_dir or repo_root / "target" / "packaged-consumer" / "target"
    ).resolve()
    diagnostics.mkdir(parents=True, exist_ok=True)
    diagnostics = Path(tempfile.mkdtemp(prefix="run-", dir=diagnostics))
    return args, repo_root, diagnostics, target_dir


def _consumer_environment(repo_root: Path, environ: Mapping[str, str]) -> dict[str, str]:
    """Carry the selected toolchain into the external workspaces.

    PostgreSQL connection settings are forwarded explicitly so a local or CI
    service can be reached without inheriting unrelated ambient variables.
    """
    env = dict(environ)
    env["CARGO_TERM_COLOR"] = "never"
    # The consumers run outside the repository, where rustup does not see
    # rust-toolchain.toml. Pin the repository's channel explicitly so the
    # qualification uses the same toolchain in the checkout and in CI.
    channel = pinned_channel(repo_root)
    if channel and not env.get("RUSTUP_TOOLCHAIN"):
        env["RUSTUP_TOOLCHAIN"] = channel
    postgres_url = environ.get(PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE)
    if postgres_url is not None:
        env[PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE] = postgres_url
    return env


def _publish_archive(diagnostics: Path, manifest: str, digest: str) -> None:
    """Record the exact packaged manifest and digest before running consumers."""
    (diagnostics / "package-sha256.txt").write_text(f"{digest}\n", encoding="utf-8")
    (diagnostics / "archive-manifest.toml").write_text(manifest, encoding="utf-8")


def _candidate_details(
    context: ConsumerContext, digest: str, git: list[str]
) -> list[str]:
    """Probe the checkout specified by the context with explicit tool commands."""
    cwd, env = context.repo_root, context.env
    return [
        f"archive: {context.archive}",
        f"sha256: {digest}",
        f"source-tree: {_source_tree_state(git, cwd, env)}",
        f"cargo: {_version_line(context.command, cwd, env)}",
    ]


def _save_summary(diagnostics: Path, report: str) -> None:
    """Persist the report before displaying it."""
    (diagnostics / "summary.txt").write_text(report + "\n", encoding="utf-8")


def _package_target(root: Path) -> Path:
    """Allocate an archive destination that concurrent runs cannot replace."""
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="archive-", dir=root))


def main(
    argv: list[str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Package the candidate, then qualify all configured consumers.

    Parameters
    ----------
    argv : list[str] or None
        Optional command-line argument vector.
    environ : mapping of str to str or None, default=None
        Process environment override; ``None`` reads ``os.environ``.

    Returns
    -------
    int
        Zero on success or one for a handled qualification failure.

    Raises
    ------
    SystemExit
        If argument parsing rejects the command line.
    ValueError
        If the Cargo launcher contains malformed shell quoting.
    OSError
        If preparing paths or saving failure diagnostics fails.
    """
    environment = os.environ if environ is None else environ
    args, repo_root, diagnostics, target_dir = prepare_qualification_run(
        argv, environment.get("CARGO", "cargo"), Path(__file__).resolve().parents[1]
    )
    print(f"Diagnostics: {diagnostics}", flush=True)
    summary = ["packaged consumer qualification"]
    try:
        for postgres_case in (case for case in CASES if case.backend == "postgres"):
            require_postgres_url(environment, postgres_case)
        command = cargo_command(args.cargo)
        env = _consumer_environment(repo_root, environment)
        target = _package_target(repo_root / "target" / "packaged-consumer")
        package = package_candidate(CargoRunner(command, repo_root, env), diagnostics, target)
        _publish_archive(diagnostics, package.manifest, package.digest)
        context = ConsumerContext(
            repo_root, package.archive, package.version, package.name,
            target_dir, diagnostics, command, env,
        )
        summary.extend(_candidate_details(context, package.digest, ["git"]))
        status = 0
        for result in qualify_consumers(context):
            summary.append(_case_line(result))
            if result.error is not None:
                status = 1
                break
    except (
        QualificationError,
        OSError,
        tomllib.TOMLDecodeError,
        tarfile.TarError,
        KeyError,
    ) as error:
        summary.append(f"FAILED: {error}")
        status = 1
    report = "\n".join(summary)
    _save_summary(diagnostics, report)
    print(report, file=sys.stderr if status else sys.stdout)
    return status


if __name__ == "__main__":
    raise SystemExit(main())

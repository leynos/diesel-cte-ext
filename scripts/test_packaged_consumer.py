#!/usr/bin/env python3
"""Package diesel-cte-ext and qualify fresh resolver-2 consumers.

The script builds the exact candidate archive with ``cargo package``, extracts
it into a new temporary directory, and materializes each fixture under
``tests/packaged_consumer`` beside it. Each consumer generates its own
lockfile online, then inspects and runs its normal dependency graph with
``--locked``.

Diagnostics, including the candidate SHA-256, selected versions, normal trees,
lockfiles, and bounded command logs, are written to ``--diagnostics-dir`` so a
continuous-integration job can upload them on success or failure.

Usage:

    python3 scripts/test_packaged_consumer.py [--repo-root PATH]
        [--diagnostics-dir PATH] [--target-dir PATH] [--cargo COMMAND]
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from packaged_consumer_checks import (
    CASES,
    MAX_LOG_BYTES,
    CaseSpec,
    QualificationError,
    bounded,
    inspect_archive,
    parse_tree,
    render_manifest,
    verify_tree,
)


def cargo_command(raw: str) -> list[str]:
    """Turn the Cargo override into an argv, preserving a spaced executable path."""
    if Path(raw).is_file():
        return [str(Path(raw).absolute())]
    command = shlex.split(raw)
    if not command:
        raise QualificationError("the Cargo command is empty")
    if Path(command[0]).is_file():
        command[0] = str(Path(command[0]).absolute())
    return command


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
    """Run Cargo within one consumer or package directory and environment."""

    command: list[str]
    cwd: Path
    env: dict[str, str]

    def run(
        self, args: list[str], log_path: Path, label: str
    ) -> subprocess.CompletedProcess[str]:
        """Run a command, retain its bounded log, and propagate failure."""
        argv = [*self.command, *args]
        result = subprocess.run(
            argv,
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(
            bounded(_log_text(argv, self.cwd, result), MAX_LOG_BYTES), encoding="utf-8"
        )
        if result.returncode != 0:
            detail = bounded(f"{result.stdout}\n{result.stderr}", 16 * 1024)
            raise QualificationError(
                f"{label} failed with status {result.returncode}; see {log_path}\n{detail}"
            )
        return result


def package_candidate(
    repo_root: Path,
    command: list[str],
    diagnostics: Path,
    env: dict[str, str],
) -> tuple[Path, str, str, str]:
    """Package the repository candidate and return path, version, name, hash."""
    manifest = tomllib.loads((repo_root / "Cargo.toml").read_text(encoding="utf-8"))
    name = manifest["package"]["name"]
    version = manifest["package"]["version"]
    archive = repo_root / "target" / "package" / f"{name}-{version}.crate"
    archive.unlink(missing_ok=True)
    package_env = dict(env)
    package_env["CARGO_TARGET_DIR"] = str(repo_root / "target")
    CargoRunner(command, repo_root, package_env).run(
        [
            "package",
            "--locked",
            "--no-verify",
            "--allow-dirty",
            "--manifest-path",
            str(repo_root / "Cargo.toml"),
        ],
        diagnostics / "package.log",
        "cargo package",
    )
    if not archive.is_file():
        raise QualificationError(f"cargo package did not create {archive}")
    manifest_text, digest = inspect_archive(archive, name, version)
    (diagnostics / "package-sha256.txt").write_text(f"{digest}\n", encoding="utf-8")
    (diagnostics / "archive-manifest.toml").write_text(manifest_text, encoding="utf-8")
    return archive, version, name, digest


@dataclass(frozen=True)
class ConsumerContext:
    """Inputs shared by the independent consumer qualification cases."""

    repo_root: Path
    archive: Path
    version: str
    name: str
    target_dir: Path
    diagnostics: Path
    command: list[str]
    env: dict[str, str]


def materialize_consumer(
    context: ConsumerContext, case: CaseSpec, work_root: Path
) -> Path:
    """Extract the archive beside a fresh, unlocked consumer workspace."""
    case_dir = work_root / case.name
    consumer = case_dir / "consumer"
    artifact_root = case_dir / "artifact"
    artifact_root.mkdir(parents=True)
    with tarfile.open(context.archive, "r:gz") as tar:
        tar.extractall(artifact_root, filter="data")
    artifact = artifact_root / f"{context.name}-{context.version}"
    shutil.copytree(
        context.repo_root / "tests" / "packaged_consumer" / case.name,
        consumer,
        ignore=shutil.ignore_patterns("target"),
    )
    manifest_path = consumer / "Cargo.toml"
    manifest_path.write_text(
        render_manifest(
            manifest_path.read_text(encoding="utf-8"), artifact, context.version
        ),
        encoding="utf-8",
    )
    case_diag = context.diagnostics / case.name
    case_diag.mkdir(parents=True, exist_ok=True)
    shutil.copy2(manifest_path, case_diag / "Cargo.toml")
    if (consumer / "Cargo.lock").exists():
        raise QualificationError(f"{case.name}: fixture must not carry a lockfile")

    return consumer


def qualify_case(
    context: ConsumerContext, case: CaseSpec, work_root: Path
) -> dict[str, str]:
    """Qualify one fresh consumer's dependency graph and runtime result."""
    consumer = materialize_consumer(context, case, work_root)
    case_diag = context.diagnostics / case.name
    case_env = dict(context.env)
    case_env["CARGO_TARGET_DIR"] = str(context.target_dir / case.name)
    case_env.pop("CARGO_NET_OFFLINE", None)
    runner = CargoRunner(context.command, consumer, case_env)
    runner.run(
        ["generate-lockfile"],
        case_diag / "generate-lockfile.log",
        f"{case.name}: cargo generate-lockfile",
    )
    shutil.copy2(consumer / "Cargo.lock", case_diag / "Cargo.lock")
    tree_result = runner.run(
        ["tree", "--locked", "--edges", "normal", "--format", "{p}|{f}"],
        case_diag / "tree.log",
        f"{case.name}: cargo tree",
    )
    (case_diag / "normal-tree.txt").write_text(tree_result.stdout, encoding="utf-8")
    selected = verify_tree(case, parse_tree(tree_result.stdout), context.version)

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
    return selected


def _version_line(
    command: list[str], args: list[str], env: dict[str, str]
) -> str:
    """Return a best-effort tool version line for the diagnostics summary."""
    try:
        result = subprocess.run(
            [*command, *args],
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError as error:
        return f"{args}: unavailable ({error})"
    return (result.stdout or result.stderr).strip()


def _source_tree_state(repo_root: Path, env: dict[str, str]) -> str:
    """Describe the checkout revision and whether it has local changes."""
    try:
        head = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        status = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain"],
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError as error:
        return f"unavailable ({error})"
    revision = head.stdout.strip() if head.returncode == 0 else "unknown"
    clean = status.returncode == 0 and not status.stdout.strip()
    return f"{revision} ({'clean' if clean else 'dirty'})"


def pinned_channel(repo_root: Path) -> str | None:
    """Return the repository's pinned toolchain channel, if one is declared."""
    toolchain_file = repo_root / "rust-toolchain.toml"
    if not toolchain_file.is_file():
        return None
    manifest = tomllib.loads(toolchain_file.read_text(encoding="utf-8"))
    channel = manifest.get("toolchain", {}).get("channel")
    return channel if isinstance(channel, str) and channel else None


def qualify_consumers(context: ConsumerContext, summary: list[str]) -> None:
    """Run the case matrix and retain both successful and failing case names."""
    with tempfile.TemporaryDirectory(prefix="diesel-cte-ext-consumers-") as work:
        for case in CASES:
            (context.diagnostics / case.name).mkdir(exist_ok=True)
            try:
                selected = qualify_case(context, case, Path(work))
            except QualificationError as error:
                summary.append(f"{case.name}: FAIL {error}")
                raise
            versions = ", ".join(
                f"{package}={selected[package]}" for package in sorted(selected)
            )
            summary.append(f"{case.name}: PASS ({versions})")


def qualification_paths(
    argv: list[str] | None,
) -> tuple[argparse.Namespace, Path, Path, Path]:
    """Parse options and create an independent diagnostics directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    default_repo = Path(__file__).resolve().parents[1]
    parser.add_argument("--repo-root", type=Path, default=default_repo)
    parser.add_argument("--diagnostics-dir", type=Path, default=None)
    parser.add_argument("--target-dir", type=Path, default=None)
    parser.add_argument("--cargo", default=os.environ.get("CARGO", "cargo"))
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
    print(f"Diagnostics: {diagnostics}", flush=True)
    return args, repo_root, diagnostics, target_dir


def main(argv: list[str] | None = None) -> int:
    """Package and qualify every consumer, writing bounded diagnostics."""
    args, repo_root, diagnostics, target_dir = qualification_paths(argv)
    summary = ["packaged consumer qualification"]
    try:
        command = cargo_command(args.cargo)
        env = dict(os.environ)
        env["CARGO_TERM_COLOR"] = "never"
        # The consumers run outside the repository, where rustup does not see
        # rust-toolchain.toml. Pin the repository's channel explicitly so the
        # qualification uses the same toolchain in the checkout and in CI.
        channel = pinned_channel(repo_root)
        if channel and not env.get("RUSTUP_TOOLCHAIN"):
            env["RUSTUP_TOOLCHAIN"] = channel
        archive, version, name, digest = package_candidate(
            repo_root, command, diagnostics, env
        )
        summary.extend(
            [
                f"archive: {archive}",
                f"sha256: {digest}",
                f"source-tree: {_source_tree_state(repo_root, env)}",
                f"cargo: {_version_line(command, ['--version'], env)}",
                f"rustc: {_version_line(['rustc'], ['--version'], env)}",
            ]
        )
        context = ConsumerContext(
            repo_root, archive, version, name, target_dir, diagnostics, command, env
        )
        qualify_consumers(context, summary)
        (diagnostics / "summary.txt").write_text(
            "\n".join(summary) + "\n", encoding="utf-8"
        )
        print("\n".join(summary))
        return 0
    except (
        QualificationError,
        OSError,
        tomllib.TOMLDecodeError,
        tarfile.TarError,
        KeyError,
    ) as error:
        summary.append(f"FAILED: {error}")
        (diagnostics / "summary.txt").write_text(
            "\n".join(summary) + "\n", encoding="utf-8"
        )
        print("\n".join(summary), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

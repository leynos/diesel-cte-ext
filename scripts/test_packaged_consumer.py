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
from collections.abc import Mapping
import os
import shlex
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

from packaged_consumer_checks import CASES, QualificationError
from packaged_consumer_process import ProcessLimits, ProcessRequest, run_bounded
from packaged_consumer_runner import ConsumerContext, package_candidate, qualify_case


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


def _version_line(
    command: list[str], args: list[str], env: dict[str, str]
) -> str:
    """Return a best-effort tool version line for the diagnostics summary."""
    try:
        output = run_bounded(
            ProcessRequest([*command, *args], Path.cwd(), env),
            ProcessLimits(timeout_seconds=30),
        )
        if output.failure is not None:
            return f"{args}: unavailable ({output.failure})"
        result = output.completed
    except OSError as error:
        return f"{args}: unavailable ({error})"
    return (result.stdout or result.stderr).strip()


def _source_tree_state(repo_root: Path, env: dict[str, str]) -> str:
    """Describe the checkout revision and whether it has local changes."""
    try:
        head_output = run_bounded(
            ProcessRequest(["git", "-C", str(repo_root), "rev-parse", "HEAD"], repo_root, env),
            ProcessLimits(timeout_seconds=30),
        )
        status_output = run_bounded(
            ProcessRequest(["git", "-C", str(repo_root), "status", "--porcelain"], repo_root, env),
            ProcessLimits(timeout_seconds=30),
        )
        if head_output.failure or status_output.failure:
            return f"unavailable ({head_output.failure or status_output.failure})"
        head, status = head_output.completed, status_output.completed
    except OSError as error:
        return f"unavailable ({error})"
    revision = head.stdout.strip() if head.returncode == 0 else "unknown"
    clean = status.returncode == 0 and not status.stdout.strip()
    return f"{revision} ({'clean' if clean else 'dirty'})"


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


def qualify_consumers(context: ConsumerContext, summary: list[str]) -> None:
    """Run every independent fixture and append its outcome to a summary.

    Parameters
    ----------
    context : ConsumerContext
        Candidate and output paths shared by all cases.
    summary : list[str]
        Mutable report lines owned by the caller.

    Raises
    ------
    OSError
        If workspace, Cargo or diagnostic operations fail.
    QualificationError
        Immediately when a case fails, after adding its failure to ``summary``.
    """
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


def prepare_qualification_run(
    argv: list[str] | None, cargo: str,
) -> tuple[argparse.Namespace, Path, Path, Path]:
    """Parse command-line options and allocate run-specific output paths.

    Parameters
    ----------
    argv : list[str] or None
        Optional argument vector. ``None`` reads the process command line.
    cargo : str
        Default Cargo launcher from the invocation environment.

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
    default_repo = Path(__file__).resolve().parents[1]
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
    """Carry the selected toolchain into the external workspaces."""
    env = dict(environ)
    env["CARGO_TERM_COLOR"] = "never"
    # The consumers run outside the repository, where rustup does not see
    # rust-toolchain.toml. Pin the repository's channel explicitly so the
    # qualification uses the same toolchain in the checkout and in CI.
    channel = pinned_channel(repo_root)
    if channel and not env.get("RUSTUP_TOOLCHAIN"):
        env["RUSTUP_TOOLCHAIN"] = channel
    return env


def _candidate_details(context: ConsumerContext, digest: str) -> list[str]:
    """Collect provenance from the same toolchain used by the consumers."""
    env = context.env
    return [
        f"archive: {context.archive}",
        f"sha256: {digest}",
        f"source-tree: {_source_tree_state(context.repo_root, env)}",
        f"cargo: {_version_line(context.command, ['--version'], env)}",
        f"rustc: {_version_line(['rustc'], ['--version'], env)}",
    ]


def _publish_summary(diagnostics: Path, lines: list[str], status: int) -> None:
    """Keep the saved summary identical to the terminal report."""
    report = "\n".join(lines)
    (diagnostics / "summary.txt").write_text(report + "\n", encoding="utf-8")
    print(report, file=sys.stderr if status else sys.stdout)


def main(argv: list[str] | None = None) -> int:
    """Package the candidate, then qualify all configured consumers.

    Parameters
    ----------
    argv : list[str] or None
        Optional command-line argument vector.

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
    args, repo_root, diagnostics, target_dir = prepare_qualification_run(
        argv, os.environ.get("CARGO", "cargo")
    )
    print(f"Diagnostics: {diagnostics}", flush=True)
    summary = ["packaged consumer qualification"]
    try:
        command = cargo_command(args.cargo)
        env = _consumer_environment(repo_root, os.environ)
        archive, version, name, digest = package_candidate(
            repo_root, command, diagnostics, env
        )
        context = ConsumerContext(
            repo_root, archive, version, name, target_dir, diagnostics, command, env
        )
        summary.extend(_candidate_details(context, digest))
        qualify_consumers(context, summary)
        status = 0
    except (
        QualificationError,
        OSError,
        tomllib.TOMLDecodeError,
        tarfile.TarError,
        KeyError,
    ) as error:
        summary.append(f"FAILED: {error}")
        status = 1
    _publish_summary(diagnostics, summary, status)
    return status


if __name__ == "__main__":
    raise SystemExit(main())

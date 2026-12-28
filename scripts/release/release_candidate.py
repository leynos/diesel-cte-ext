"""Record and verify the single crate release candidate without credentials.

For example, ``record --candidate target/release/candidate.json
--manifest-path Cargo.toml --package-directory target/package --commit <sha>`` retains the archive and
its identity. Lading consumes ``digests`` before it uploads any bytes.
"""

import argparse
import os
import sys
import tarfile
from collections.abc import Mapping
from pathlib import Path
from urllib.request import urlopen

import release_commands as commands
from release_artifact import read_candidate
from release_registry import Opener
from release_validation import ReleaseIdentity


def build_parser() -> argparse.ArgumentParser:
    """Describe the commands and paths accepted by the release interface.

    Returns
    -------
    argparse.ArgumentParser
        Parser with command-specific required arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    required = {
        "record": ("manifest-path", "package-directory", "commit"),
        "check": ("package-directory", "commit"),
        "digests": ("output",),
        "survey": ("github-output",),
        "verify": ("commit",),
        "check-rehearsal": ("report",),
    }
    for name, options in required.items():
        command = subparsers.add_parser(name)
        command.add_argument("--candidate", required=True, type=Path)
        command.add_argument("--tag", default="")
        for option in options:
            kind = str if option == "commit" else Path
            command.add_argument("--" + option, required=True, type=kind)
    return parser


def execute(
    args: argparse.Namespace,
    *,
    opener: Opener = urlopen,
    summary_path: Path | None = None,
) -> None:
    """Dispatch a parsed command after reading its validated candidate.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed command name and the paths required by that command.
    opener : Opener
        Registry transport forwarded only to network commands.
    summary_path : Path | None
        Explicit destination for the survey decision summary.

    Raises
    ------
    ValueError, OSError, KeyError, TypeError, tarfile.TarError
        Candidate decoding or command execution failed.
    """
    if args.command == "record":
        commands.record(
            args.manifest_path,
            args.package_directory,
            args.candidate,
            ReleaseIdentity(args.commit, args.tag),
        )
        return
    candidate = read_candidate(args.candidate)
    if args.command == "survey":
        commands.write_survey(
            args.github_output, candidate, opener=opener, summary_path=summary_path
        )
        return
    if args.command == "verify":
        commands.verify_candidate(
            args.candidate.parent,
            candidate,
            ReleaseIdentity(args.commit, args.tag),
            opener=opener,
        )
        return
    if args.command == "check":
        commands.check_candidate(
            args.package_directory, candidate, ReleaseIdentity(args.commit, args.tag)
        )
        return
    if args.command == "digests":
        commands.write_digests(args.output, candidate)
        return
    commands.check_rehearsal(args.report, candidate)


def main(
    argv: list[str] | None = None,
    *,
    opener: Opener = urlopen,
    environment: Mapping[str, str] | None = None,
) -> int:
    """Execute a release command and return a nonzero result on refusal.

    Parameters
    ----------
    argv : list[str] | None
        Command arguments, or None to read the process arguments.
    opener : Opener
        Injectable registry transport supplied at the command boundary.
    environment : Mapping[str, str] | None
        Explicit process environment used to select GITHUB_STEP_SUMMARY.
        None leaves summary output disabled, including direct test calls.

    Returns
    -------
    int
        Zero on success, one on candidate refusal.

    Raises
    ------
    SystemExit
        Required arguments are absent or command syntax is invalid.
    """
    args = build_parser().parse_args(argv)
    summary = (
        environment.get("GITHUB_STEP_SUMMARY") if environment is not None else None
    )
    summary_path = Path(summary) if summary else None
    try:
        execute(args, opener=opener, summary_path=summary_path)
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError) as error:
        print(f"release candidate refused ({args.command}): {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(environment=os.environ))

"""Typed file and identity inputs shared by release command fixtures.

The CLI and dispatch suites share ReleaseFiles and command_arguments to
exercise the same argument parser as the release workflows. The paths belong
to a temporary candidate and never select the live registry for upload.
"""

from dataclasses import dataclass
from pathlib import Path

COMMIT = "a" * 40
VERSION = "0.4.0-beta1"


@dataclass(frozen=True)
class ReleaseFiles:
    """Paths and source identity used by the release CLI fixtures.

    Parameters
    ----------
    manifest_path, candidate, package_directory, github_output, output, report : Path
        Explicit fixture inputs and command output locations.
    commit, tag : str
        Source identity of the packaged release.
    """

    manifest_path: Path
    candidate: Path
    package_directory: Path
    commit: str
    tag: str
    github_output: Path
    output: Path
    report: Path


def command_arguments(command: str, args: ReleaseFiles) -> list[str]:
    """Render the real required arguments for one release command.

    Parameters
    ----------
    command : str
        Release subcommand whose arguments are required.
    args : ReleaseFiles
        Paths created by the qualified archive fixture.

    Returns
    -------
    list[str]
        Arguments accepted by the real command parser.
    """
    options = {
        "record": [
            "--manifest-path",
            str(args.manifest_path),
            "--package-directory",
            str(args.package_directory),
            "--commit",
            args.commit,
            "--tag",
            args.tag,
        ],
        "check": [
            "--package-directory",
            str(args.package_directory),
            "--commit",
            args.commit,
            "--tag",
            args.tag,
        ],
        "survey": ["--github-output", str(args.github_output)],
        "digests": ["--output", str(args.output)],
        "verify": ["--commit", args.commit, "--tag", args.tag],
        "check-rehearsal": ["--report", str(args.report)],
    }
    return [command, "--candidate", str(args.candidate), *options[command]]

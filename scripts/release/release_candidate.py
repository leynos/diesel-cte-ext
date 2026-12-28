"""Record and verify the single crate release candidate without credentials.

For example, ``record --candidate target/release/candidate.json
--package-directory target/package --commit <sha>`` retains the archive and
its identity. Lading consumes ``digests`` before it uploads any bytes.
"""

import argparse
import json
import re
import shutil
import sys
import tarfile
import tomllib
from functools import partial
from pathlib import Path
from urllib.request import urlopen

from release_artifact import (
    VERSION,
    digest,
    filename,
    inspect_archive,
    read_candidate,
    require,
)
from release_registry import (
    NAME,
    Opener,
    publication_action,
    registry_checksum,
    verify,
)


def record(args: argparse.Namespace) -> None:
    """Retain the archive beside its record after checking package and tag.

    Parameters
    ----------
    args : argparse.Namespace
        Manifest and source package paths, target record path, commit and tag.

    Raises
    ------
    ValueError, OSError, tarfile.TarError
        The manifest or archive is invalid, or retention failed.
    """
    package = tomllib.loads(Path("Cargo.toml").read_text())["package"]
    version = package["version"]
    require(
        package["name"] == NAME and bool(VERSION.fullmatch(version)),
        "invalid manifest identity",
    )
    require(args.tag in ("", "v" + version), "release tag differs from package version")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", args.commit)), "invalid commit")
    candidate = {
        "name": NAME,
        "version": version,
        "commit": args.commit,
        "tag": args.tag,
        "sha256": "",
    }
    source = args.package_directory / filename(candidate)
    inspect_archive(source, version, args.commit)
    candidate["sha256"] = digest(source)
    args.candidate.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, args.candidate.parent / source.name)
    args.candidate.write_text(json.dumps(candidate, indent=2) + "\n")


def rehearsal(candidate: dict[str, str], report: str) -> None:
    """Reject missing, duplicate, or unverified Lading archive outcomes.

    Parameters
    ----------
    candidate : dict[str, str]
        Expected package version for the archive summary.
    report : str
        Captured Lading archive summary.

    Raises
    ------
    ValueError
        The archive summary is missing, repeated, or does not verify the candidate.
    """
    lines = report.splitlines()
    headers = [
        i for i, line in enumerate(lines) if line.startswith("Archive checks against ")
    ]
    require(len(headers) == 1, "expected one Lading archive summary")
    rows = []
    for line in lines[headers[0] + 1 :]:
        if not line.startswith("- "):
            break
        rows.append(line)
    prefix = f"- {NAME} {candidate['version']}: "
    accepted = [
        "verified (dry-run publish archive matches)",
        "already published and identical (skipping cargo publish)",
    ]
    require(
        len(rows) == 1 and rows[0] in [prefix + result for result in accepted],
        "Lading must verify exactly the candidate archive",
    )


def build_parser() -> argparse.ArgumentParser:
    """Describe the commands and paths accepted by the release interface.

    Returns
    -------
    argparse.ArgumentParser
        Parser with command-specific required arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    required = {
        "record": ("package-directory", "commit"),
        "check": ("package-directory", "commit"),
        "digests": ("output",),
        "survey": ("github-output",),
        "verify": ("commit",),
        "check-rehearsal": ("report",),
    }
    for name, options in required.items():
        command = commands.add_parser(name)
        command.add_argument("--candidate", required=True, type=Path)
        command.add_argument("--tag", default="")
        for option in options:
            kind = str if option == "commit" else Path
            command.add_argument("--" + option, required=True, type=kind)
    return parser


def check_candidate(args: argparse.Namespace, candidate: dict[str, str]) -> None:
    """Compare a freshly packaged archive with the retained candidate.

    Parameters
    ----------
    args : argparse.Namespace
        Package directory plus the expected source commit and release tag.
    candidate : dict[str, str]
        Retained identity to compare with the newly packaged archive.

    Raises
    ------
    ValueError, OSError, tarfile.TarError
        Repackaged identity or bytes differ, or the archive cannot be read.
    """
    require(
        candidate["commit"] == args.commit and candidate["tag"] == args.tag,
        "candidate commit or tag differs from this run",
    )
    path = args.package_directory / filename(candidate)
    inspect_archive(path, candidate["version"], args.commit)
    require(
        digest(path) == candidate["sha256"], "reproduced archive differs from candidate"
    )


def write_digests(args: argparse.Namespace, candidate: dict[str, str]) -> None:
    """Write the candidate digest in Lading's expected archive format.

    Parameters
    ----------
    args : argparse.Namespace
        Destination output path for the Lading digest list.
    candidate : dict[str, str]
        Qualified SHA-256 and package identity to render.

    Raises
    ------
    OSError
        The digest output file cannot be written.
    """
    args.output.write_text(f"{candidate['sha256']}  {filename(candidate)}\n")


def write_action(path: Path, action: str, version: str) -> None:
    """Append a publication decision to the GitHub output file.

    Parameters
    ----------
    path : Path
        Existing output file whose other job outputs must be preserved.
    action : str
        Publication decision produced by the registry policy.
    version : str
        Validated package version for downstream jobs.

    Raises
    ------
    OSError
        The workflow output could not be appended.
    """
    with path.open("a") as output:
        output.write(f"action={action}\nversion={version}\n")


def write_survey(
    args: argparse.Namespace, candidate: dict[str, str], *, opener: Opener = urlopen
) -> None:
    """Record the registry publication decision in the workflow output file.

    Parameters
    ----------
    args : argparse.Namespace
        GitHub output file to append the release decision to.
    candidate : dict[str, str]
        Tagged package identity to look up in the public registry.
    opener : Opener
        HTTP adapter used to query registry metadata without credentials.

    Raises
    ------
    ValueError, OSError
        Registry state is invalid or conflicting, or an HTTP or output operation failed.
    """
    checksum = registry_checksum(candidate, opener)
    action = publication_action(candidate, checksum)
    write_action(args.github_output, action, candidate["version"])


def verify_candidate(
    args: argparse.Namespace, candidate: dict[str, str], *, opener: Opener = urlopen
) -> None:
    """Check retained archive identity before verifying the public registry.

    Parameters
    ----------
    args : argparse.Namespace
        Retained record path plus the expected source commit and tag.
    candidate : dict[str, str]
        Qualified identity whose retained archive and public bytes must agree.
    opener : Opener
        HTTP adapter used for registry metadata and published archive bytes.

    Raises
    ------
    ValueError, OSError, tarfile.TarError
        Identity or bytes differ, or an archive or registry read failed.
    """
    require(
        candidate["commit"] == args.commit and candidate["tag"] == args.tag,
        "verification identity differs from this run",
    )
    path = args.candidate.parent / filename(candidate)
    require(
        digest(path) == candidate["sha256"], "retained archive differs from candidate"
    )
    inspect_archive(path, candidate["version"], args.commit)
    verify(candidate, opener)


def check_rehearsal(args: argparse.Namespace, candidate: dict[str, str]) -> None:
    """Validate the Lading report read from the supplied file.

    Parameters
    ----------
    args : argparse.Namespace
        Path to the captured Lading rehearsal report.
    candidate : dict[str, str]
        Package identity requiring exactly one verified archive outcome.

    Raises
    ------
    ValueError, OSError
        The report cannot be read or fails to verify the candidate.
    """
    rehearsal(candidate, args.report.read_text())


def execute(args: argparse.Namespace, *, opener: Opener = urlopen) -> None:
    """Dispatch a parsed command after reading its validated candidate.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed command name and the paths required by that command.
    opener : Opener
        Registry transport forwarded only to network commands.

    Raises
    ------
    ValueError, OSError, KeyError, TypeError, tarfile.TarError
        Candidate decoding or command execution failed.
    """
    if args.command == "record":
        record(args)
        return
    handlers = {
        "check": check_candidate,
        "digests": write_digests,
        "survey": partial(write_survey, opener=opener),
        "verify": partial(verify_candidate, opener=opener),
        "check-rehearsal": check_rehearsal,
    }
    handlers[args.command](args, read_candidate(args.candidate))


def main(argv: list[str] | None = None, *, opener: Opener = urlopen) -> int:
    """Execute a release command and return a nonzero result on refusal.

    Parameters
    ----------
    argv : list[str] | None
        Command arguments, or None to read the process arguments.
    opener : Opener
        Injectable registry transport supplied at the command boundary.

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
    try:
        execute(args, opener=opener)
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError) as error:
        print(f"release candidate refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Compose release archive, registry, report and output adapters at command boundaries."""

import argparse
import json
import re
import shutil
import tomllib
from pathlib import Path
from urllib.request import urlopen

from release_artifact import VERSION, digest, filename, inspect_archive, require
from release_output import write_action
from release_registry import (
    NAME,
    Opener,
    fetch_registry_checksum,
    publication_action,
    verify,
)
from release_rehearsal import rehearsal


def record(args: argparse.Namespace, *, manifest_path: Path) -> None:
    """Retain the archive beside its record after checking package and tag.

    Parameters
    ----------
    args : argparse.Namespace
        Source package directory, target record path, commit and tag.
    manifest_path : Path
        Explicit manifest whose package identity must match the archive.

    Raises
    ------
    ValueError, OSError, tarfile.TarError
        The manifest or archive is invalid, or retention failed.
    """
    package = tomllib.loads(manifest_path.read_text())["package"]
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


def write_survey(
    output_path: Path, candidate: dict[str, str], *, opener: Opener = urlopen
) -> None:
    """Record the registry publication decision in the workflow output file.

    Parameters
    ----------
    output_path : Path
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
    checksum = fetch_registry_checksum(candidate, opener)
    action = publication_action(candidate, checksum)
    write_action(output_path, action, candidate["version"])


def verify_candidate(
    archive_directory: Path,
    candidate: dict[str, str],
    identity: tuple[str, str],
    *,
    opener: Opener = urlopen,
) -> None:
    """Check retained archive identity before verifying the public registry.

    Parameters
    ----------
    archive_directory : Path
        Directory containing the retained candidate archive.
    identity : tuple[str, str]
        Expected source commit and tag in that order.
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
        (candidate["commit"], candidate["tag"]) == identity,
        "verification identity differs from this run",
    )
    path = archive_directory / filename(candidate)
    require(
        digest(path) == candidate["sha256"], "retained archive differs from candidate"
    )
    inspect_archive(path, candidate["version"], identity[0])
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

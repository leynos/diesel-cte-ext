"""Compose release archive, registry, report and output adapters at command boundaries.

The release CLI delegates its parsed operations here. Manifest identity rules
produce candidate data before archive inspection and persistence, while survey
and verification compose the HTTP adapters with workflow output and diagnostics.
"""

import json
import re
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from release_artifact import VERSION, digest, filename, inspect_archive
from release_output import report_decision, write_action
from release_registry import (
    Opener,
    fetch_registry_checksum,
    publication_action,
    verify,
)
from release_rehearsal import rehearsal
from release_validation import NAME, ReleaseIdentity, require


def record(
    manifest_path: Path,
    package_directory: Path,
    candidate_path: Path,
    identity: ReleaseIdentity,
) -> None:
    """Retain the archive beside its record after checking package and tag.

    Parameters
    ----------
    package_directory : Path
        Directory containing Cargo's verified package archive.
    candidate_path : Path
        Destination identity record and retained archive directory.
    identity : ReleaseIdentity
        Source commit and release tag to bind to the candidate.
    manifest_path : Path
        Explicit manifest whose package identity must match the archive.

    Raises
    ------
    ValueError, OSError, tarfile.TarError
        The manifest or archive is invalid, or retention failed.
    """
    package = tomllib.loads(manifest_path.read_text(encoding="utf-8"))["package"]
    candidate = _manifest_candidate(package, identity)
    source = package_directory / filename(candidate)
    inspect_archive(source, candidate["version"], identity.commit)
    candidate["sha256"] = digest(source)
    _retain_candidate(source, candidate_path, candidate)


def _manifest_candidate(
    package: dict[str, Any], identity: ReleaseIdentity
) -> dict[str, str]:
    """Validate parsed manifest identity without reading or retaining files."""
    version = package["version"]
    require(
        isinstance(version, str)
        and package["name"] == NAME
        and bool(VERSION.fullmatch(version)),
        "invalid manifest identity",
    )
    require(
        identity.tag in ("", "v" + version), "release tag differs from package version"
    )
    require(bool(re.fullmatch(r"[0-9a-f]{40}", identity.commit)), "invalid commit")
    return {
        "name": NAME,
        "version": version,
        "commit": identity.commit,
        "tag": identity.tag,
        "sha256": "",
    }


def _retain_candidate(
    source: Path, candidate_path: Path, candidate: dict[str, str]
) -> None:
    """Persist a qualified record and retain its already inspected archive bytes."""
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, candidate_path.parent / source.name)
    candidate_path.write_text(json.dumps(candidate, indent=2) + "\n", encoding="utf-8")


def check_candidate(
    package_directory: Path, candidate: dict[str, str], identity: ReleaseIdentity
) -> None:
    """Compare a freshly packaged archive with the retained candidate.

    Parameters
    ----------
    package_directory : Path
        Directory containing the freshly packaged archive.
    identity : ReleaseIdentity
        Expected clean source commit and tag.
    candidate : dict[str, str]
        Retained identity to compare with the newly packaged archive.

    Raises
    ------
    ValueError, OSError, tarfile.TarError
        Repackaged identity or bytes differ, or the archive cannot be read.
    """
    require(
        candidate["commit"] == identity.commit and candidate["tag"] == identity.tag,
        "candidate commit or tag differs from this run",
    )
    path = package_directory / filename(candidate)
    inspect_archive(path, candidate["version"], identity.commit)
    require(
        digest(path) == candidate["sha256"], "reproduced archive differs from candidate"
    )


def write_digests(output_path: Path, candidate: dict[str, str]) -> None:
    """Write the candidate digest in Lading's expected archive format.

    Parameters
    ----------
    output_path : Path
        Destination output path for the Lading digest list.
    candidate : dict[str, str]
        Qualified SHA-256 and package identity to render.

    Raises
    ------
    OSError
        The digest output file cannot be written.
    """
    output_path.write_text(
        f"{candidate['sha256']}  {filename(candidate)}\n", encoding="utf-8"
    )


def write_survey(
    output_path: Path,
    candidate: dict[str, str],
    *,
    opener: Opener = urlopen,
    summary_path: Path | None = None,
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
    summary_path : Path | None
        Explicit step-summary destination, or None to write only the log line.

    Raises
    ------
    ValueError, OSError
        Registry state is invalid or conflicting, or an HTTP or output operation failed.
    """
    checksum = fetch_registry_checksum(candidate, opener)
    action = publication_action(candidate, checksum)
    report_decision(
        f"survey crate={NAME} version={candidate['version']} "
        f"registry_checksum_exists={str(checksum is not None).lower()} action={action}",
        summary_path=summary_path,
    )
    write_action(output_path, action, candidate["version"])


def verify_candidate(
    archive_directory: Path,
    candidate: dict[str, str],
    identity: ReleaseIdentity,
    *,
    opener: Opener = urlopen,
) -> None:
    """Check retained archive identity before verifying the public registry.

    Parameters
    ----------
    archive_directory : Path
        Directory containing the retained candidate archive.
    identity : ReleaseIdentity
        Expected source commit and tag.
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
        (candidate["commit"], candidate["tag"]) == (identity.commit, identity.tag),
        "verification identity differs from this run",
    )
    path = archive_directory / filename(candidate)
    require(
        digest(path) == candidate["sha256"], "retained archive differs from candidate"
    )
    inspect_archive(path, candidate["version"], identity.commit)
    verify(candidate, opener)
    print(
        f"verify version={candidate['version']} commit={identity.commit} "
        f"tag={identity.tag or '<untagged>'} registry_checksum=matched_candidate",
        file=sys.stderr,
    )


def check_rehearsal(report_path: Path, candidate: dict[str, str]) -> None:
    """Validate the Lading report read from the supplied file.

    Parameters
    ----------
    report_path : Path
        Path to the captured Lading rehearsal report.
    candidate : dict[str, str]
        Package identity requiring exactly one verified archive outcome.

    Raises
    ------
    ValueError, OSError
        The report cannot be read or fails to verify the candidate.
    """
    rehearsal(candidate, report_path.read_text(encoding="utf-8"))

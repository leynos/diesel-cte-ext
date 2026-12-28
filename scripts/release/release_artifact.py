"""Read and validate the metadata and bytes of a single Cargo release archive.

The release_commands module uses these readers to verify Cargo metadata,
source provenance and digests before survey, publication and verification.
Only the manifest and revision record are read from the tar archive.
"""

import hashlib
import json
import re
import tarfile
import tomllib
from pathlib import Path

import release_validation as validation
from release_validation import NAME, require

VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?")


def digest(path: Path) -> str:
    """Hash archive bytes, as in ``digest(Path('crate.crate'))``.

    Parameters
    ----------
    path : Path
        File to read or verify.

    Returns
    -------
    str
        Lowercase SHA-256 of every byte in the file.

    Raises
    ------
    OSError
        The archive bytes cannot be read.
    """
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read_candidate(path: Path) -> dict[str, str]:
    """Read and validate a candidate record before using its paths or identity.

    Parameters
    ----------
    path : Path
        File to read or verify.

    Returns
    -------
    dict[str, str]
        Record with validated name, version, commit, tag and SHA-256 fields.

    Raises
    ------
    ValueError, OSError
        The candidate record is malformed, invalid, or unreadable.
    """
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), "candidate must be an object")
    require(
        set(value) == {"commit", "tag", "name", "version", "sha256"},
        "candidate has missing or unknown fields",
    )
    require(
        all(isinstance(v, str) for v in value.values()),
        "candidate fields must be strings",
    )
    require(value["name"] == NAME, "candidate names another crate")
    require(bool(VERSION.fullmatch(value["version"])), "invalid candidate version")
    require(
        bool(re.fullmatch(r"[0-9a-f]{40}", value["commit"])), "invalid candidate commit"
    )
    require(
        bool(re.fullmatch(r"[0-9a-f]{64}", value["sha256"])), "invalid candidate digest"
    )
    require(
        value["tag"] in ("", "v" + value["version"]),
        "tag does not match candidate version",
    )
    return value


def filename(candidate: dict[str, str]) -> str:
    """Return the validated candidate's Cargo archive filename.

    Parameters
    ----------
    candidate : dict[str, str]
        Validated package identity and archive SHA-256.

    Returns
    -------
    str
        Cargo archive basename for the validated package version.
    """
    return f"{NAME}-{candidate['version']}.crate"


def inspect_archive(path: Path, version: str, commit: str) -> None:
    """Require Cargo's normalized manifest and VCS identity inside the archive.

    Parameters
    ----------
    path : Path
        File to read or verify.
    version : str
        Expected package version.
    commit : str
        Expected clean source commit.

    Raises
    ------
    ValueError, OSError, KeyError, tarfile.TarError
        Archive metadata is missing, invalid, unreadable, or from another source commit.
    """
    prefix = f"{NAME}-{version}/"
    with tarfile.open(path, "r:gz") as archive:

        def read(name: str) -> bytes:
            """Read a bounded regular archive member without extracting paths."""
            member = archive.getmember(prefix + name)
            require(
                member.isfile() and member.size <= validation.LIMIT,
                f"invalid archive member {name}",
            )
            stream = archive.extractfile(member)
            require(stream is not None, f"missing archive member {name}")
            return stream.read(validation.LIMIT + 1)

        manifest = tomllib.loads(read("Cargo.toml").decode("utf-8"))["package"]
        vcs = json.loads(read(".cargo_vcs_info.json"))["git"]
        require(
            manifest["name"] == NAME and manifest["version"] == version,
            "archive package identity differs from manifest",
        )
        require(
            vcs["sha1"] == commit and not vcs.get("dirty", False),
            "archive must identify the clean candidate commit",
        )

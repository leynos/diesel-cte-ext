"""Observe public registry state and compare it with qualified candidate bytes.

The survey and verification operations in release_commands use an injected
HTTP transport. Survey distinguishes an absent version from a matching
release. Verification also compares the downloaded bytes before announcement.
"""

import hashlib
import json
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import BinaryIO
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import release_validation as validation
from release_validation import NAME, require

Opener = Callable[..., AbstractContextManager[BinaryIO]]


def fetch_registry_checksum(
    candidate: dict[str, str], opener: Opener = urlopen
) -> str | None:
    """Read crates.io metadata. Only a genuine 404 means unpublished.

    Parameters
    ----------
    candidate : dict[str, str]
        Validated package identity and archive SHA-256.
    opener : Opener
        Injected HTTP adapter accepting a request and timeout.

    Returns
    -------
    str | None
        Checksum for the matching unyanked version, or None after HTTP 404.

    Raises
    ------
    json.JSONDecodeError
        The registry returned invalid JSON.
    ValueError
        Malformed, oversized or inconsistent registry response.
    OSError
        Transport failure or HTTP error other than a missing version.
    KeyError
        The caller supplied an unvalidated candidate without a version.
    """
    request = Request(
        f"https://crates.io/api/v1/crates/{NAME}/{candidate['version']}",
        headers={"User-Agent": "diesel-cte-ext-release/1"},
    )
    try:
        with opener(request, timeout=30) as response:
            data = response.read(validation.LIMIT + 1)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    require(len(data) <= validation.LIMIT, "registry response exceeds limit")
    match json.loads(data):
        case {"version": dict() as metadata}:
            pass
        case _:
            raise ValueError("invalid registry response: expected a version object")
    require(
        metadata.get("crate") == NAME
        and metadata.get("num") == candidate["version"]
        and metadata.get("yanked") is False,
        "registry version differs or is yanked",
    )
    checksum = metadata.get("checksum")
    require(
        isinstance(checksum, str) and bool(re.fullmatch(r"[0-9a-f]{64}", checksum)),
        "invalid registry checksum",
    )
    return checksum


def publication_action(candidate: dict[str, str], checksum: str | None) -> str:
    """Choose safe recovery. A tagged conflicting release always fails.

    Parameters
    ----------
    candidate : dict[str, str]
        Validated package identity and archive SHA-256.
    checksum : str | None
        Registry checksum, or None for an unpublished version.

    Returns
    -------
    str
        Publish for a new version, otherwise skip an identical release.

    Raises
    ------
    ValueError
        The required invariant does not hold.
    """
    if checksum is None:
        return "publish"
    require(
        not candidate["tag"] or checksum == candidate["sha256"],
        "version already published with different bytes; never overwrite it",
    )
    return "skip"


def verify(candidate: dict[str, str], opener: Opener = urlopen) -> None:
    """Verify registry metadata and the public download against qualified bytes.

    Parameters
    ----------
    candidate : dict[str, str]
        Validated package identity and archive SHA-256.
    opener : Opener
        Injected HTTP adapter accepting a request and timeout.

    Raises
    ------
    ValueError, OSError
        Invalid candidate state or a failed file or network operation.
    """
    require(
        fetch_registry_checksum(candidate, opener) == candidate["sha256"],
        "registry checksum does not match candidate",
    )
    request = Request(
        f"https://static.crates.io/crates/{NAME}/{NAME}-{candidate['version']}.crate",
        headers={"User-Agent": "diesel-cte-ext-release/1"},
    )
    with opener(request, timeout=30) as response:
        archive = response.read(validation.LIMIT + 1)
    require(len(archive) <= validation.LIMIT, "registry archive exceeds limit")
    require(
        hashlib.sha256(archive).hexdigest() == candidate["sha256"],
        "published archive differs from qualified candidate",
    )

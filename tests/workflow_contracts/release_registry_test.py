"""Reject unsafe registry responses and malformed archive metadata before release.

The release_registry and release_artifact adapters must refuse inconsistent
or oversized responses. Synthetic archives and release_http_fakes exercise
these boundaries before publication or GitHub release creation.
"""

import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/release"))
import release_artifact as artifact
import release_registry as registry
from release_cli_test import release
from release_http_fakes import RegistryHTTP, version_metadata
from release_test_files import COMMIT, VERSION


def test_registry_checksum_precedes_archive(candidate: dict[str, str]) -> None:
    """Exact archive bytes cannot override a conflicting registry checksum."""
    archive = b"qualified archive bytes"
    candidate["sha256"] = hashlib.sha256(archive).hexdigest()
    metadata = version_metadata(candidate)
    metadata["checksum"] = "c" * 64
    http = RegistryHTTP(metadata, archive)
    with pytest.raises(ValueError, match="registry checksum does not match candidate"):
        registry.verify(candidate, http)
    assert http.requests == [
        (f"https://crates.io/api/v1/crates/diesel-cte-ext/{VERSION}", 30)
    ], "Conflicting registry metadata must stop before downloading archive bytes"


@pytest.mark.parametrize("checksum", ["B" * 64, "b" * 63])
def test_invalid_registry_checksum(candidate: dict[str, str], checksum: str) -> None:
    """Registry digests must have exactly 64 lowercase hexadecimal characters."""
    metadata = version_metadata(candidate)
    metadata["checksum"] = checksum
    with pytest.raises(ValueError, match="invalid registry checksum"):
        registry.fetch_registry_checksum(candidate, RegistryHTTP(metadata))


def test_registry_metadata_size(
    candidate: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A complete but oversized metadata response must fail before decoding."""
    http = RegistryHTTP(version_metadata(candidate))
    monkeypatch.setattr(registry.validation, "LIMIT", 64)
    with pytest.raises(ValueError, match="registry response exceeds limit"):
        registry.fetch_registry_checksum(candidate, http)


def test_registry_archive_size(
    candidate: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even matching public archive bytes cannot exceed the configured size bound."""
    archive = b"x" * 257
    candidate["sha256"] = hashlib.sha256(archive).hexdigest()
    http = RegistryHTTP(version_metadata(candidate), archive)
    monkeypatch.setattr(registry.validation, "LIMIT", 256)
    with pytest.raises(ValueError, match="registry archive exceeds limit"):
        registry.verify(candidate, http)


def archive_with_vcs(path: Path, vcs_type: bytes | None) -> None:
    """Construct an archive with a valid manifest and controlled VCS member shape.

    Parameters
    ----------
    path : Path
        Destination archive file.
    vcs_type : bytes | None
        Tar member type, or None to omit VCS metadata entirely.
    """
    with tarfile.open(path, "w:gz") as archive:
        content = f'[package]\nname="diesel-cte-ext"\nversion="{VERSION}"\n'.encode()
        member = tarfile.TarInfo(f"diesel-cte-ext-{VERSION}/Cargo.toml")
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))
        if vcs_type is not None:
            member = tarfile.TarInfo(f"diesel-cte-ext-{VERSION}/.cargo_vcs_info.json")
            member.type = vcs_type
            archive.addfile(member)


def test_archive_missing_vcs(tmp_path: Path) -> None:
    """A Cargo archive without source provenance must never qualify."""
    path = tmp_path / "missing-vcs.crate"
    archive_with_vcs(path, None)
    with pytest.raises(KeyError, match=re.escape(".cargo_vcs_info.json")):
        artifact.inspect_archive(path, VERSION, COMMIT)


def test_archive_nonregular_vcs(tmp_path: Path) -> None:
    """A directory bearing the VCS filename cannot supply source provenance."""
    path = tmp_path / "directory-vcs.crate"
    archive_with_vcs(path, tarfile.DIRTYPE)
    with pytest.raises(
        ValueError, match=re.escape("invalid archive member .cargo_vcs_info.json")
    ):
        artifact.inspect_archive(path, VERSION, COMMIT)


def test_archive_oversized_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse an oversized manifest before processing the archive provenance.

    Parameters
    ----------
    tmp_path : Path
        Directory for the disposable crate.
    monkeypatch : pytest.MonkeyPatch
        Restore the production member size limit after the test.
    """
    path = tmp_path / "oversized.crate"
    archive_with_vcs(path, None)
    with tarfile.open(path) as archive:
        size = archive.getmember(f"diesel-cte-ext-{VERSION}/Cargo.toml").size
    monkeypatch.setattr(artifact.validation, "LIMIT", size - 1)
    with pytest.raises(ValueError, match=r"invalid archive member Cargo\.toml"):
        artifact.inspect_archive(path, VERSION, COMMIT)


@pytest.mark.parametrize(
    "response",
    [b'{"version":"x"}', b'{"version":null}', b"{}", b"[]", b"null"],
)
def test_malformed_registry_survey(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    candidate: dict[str, str],
    response: bytes,
) -> None:
    """Refuse unexpected JSON shapes without emitting a publication decision.

    Parameters
    ----------
    tmp_path : Path
        Directory for the input record and GitHub output.
    capsys : pytest.CaptureFixture[str]
        Capture the public refusal diagnostic.
    candidate : dict[str, str]
        Valid input so execution reaches the HTTP boundary.
    response : bytes
        Valid JSON with an invalid envelope or version field.
    """
    record = tmp_path / "candidate.json"
    record.write_text(json.dumps(candidate), encoding="utf-8")
    output = tmp_path / "github-output"
    args = ["survey", "--candidate", str(record), "--github-output", str(output)]
    status = release.main(args, opener=lambda *a, **kw: io.BytesIO(response))
    assert status == 1, "an invalid registry response must fail the survey"
    error = capsys.readouterr().err
    assert error.startswith(
        "release candidate refused (survey): invalid registry response"
    ), "refusal must identify the registry response"
    assert "Traceback" not in error, "registry shape errors must be handled"
    assert not output.exists(), "a failed survey must not authorize publication"

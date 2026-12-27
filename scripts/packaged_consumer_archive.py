"""Validate the shipped archive and bind consumer manifests to its extraction.

Check package identity and feature wiring for packaged_consumer_runner.
Report contract violations through packaged_consumer_checks.QualificationError
before the runner builds a fixture against the extracted crate."""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
import tomllib
from pathlib import Path, PurePosixPath

from packaged_consumer_checks import QualificationError


def render_manifest(template: str, artifact_path: Path, version: str) -> str:
    """Point a fixture at the extracted candidate.

    Parameters
    ----------
    template : str
        TOML with one inline dependency containing ``path`` and exact
        ``version`` fields.
    artifact_path : pathlib.Path
        Extracted archive directory.
    version : str
        Candidate version.

    Returns
    -------
    str
        Template with path and ``=VERSION`` updated.

    Raises
    ------
    QualificationError
        Either expected field is missing.
    """
    # JSON basic strings share TOML escaping for quotes and backslashes.
    quoted_path = json.dumps(artifact_path.as_posix(), ensure_ascii=False).replace(
        "\x7f", "\\u007f"
    )
    rendered, paths = re.subn(
        r'(^diesel-cte-ext\s*=\s*\{[^\n]*?path\s*=\s*)"[^"]+"',
        lambda match: match.group(1) + quoted_path,
        template,
        count=1,
        flags=re.MULTILINE,
    )
    if paths != 1:
        raise QualificationError("fixture manifest has no diesel-cte-ext path")
    rendered, versions = re.subn(
        r'(^diesel-cte-ext\s*=\s*\{[^\n]*?version\s*=\s*")=[^"]+(")',
        lambda match: f"{match.group(1)}={version}{match.group(2)}",
        rendered,
        count=1,
        flags=re.MULTILINE,
    )
    if versions != 1:
        raise QualificationError("fixture manifest has no diesel-cte-ext version")
    return rendered


def _reject_fixtures(names: list[str], root: str) -> None:
    """Keep both downstream workspaces out of the shipped archive."""
    for name in names:
        relative = PurePosixPath(name).relative_to(root)
        if relative.is_relative_to("tests/feature_isolation") or relative.is_relative_to(
            "tests/packaged_consumer"
        ):
            raise QualificationError(f"archive contains test fixture {relative}")


def archive_manifest(archive: Path, root: str) -> str:
    """Read the archived manifest and reject downstream test fixtures.

    Parameters
    ----------
    archive : pathlib.Path
        Cargo package archive.
    root : str
        Archive root directory, normally ``name-version``.

    Returns
    -------
    str
        UTF-8 manifest contents.

    Raises
    ------
    QualificationError
        The manifest is missing or a fixture directory was packaged.
    tarfile.TarError
        The archive cannot be read.
    UnicodeDecodeError
        The manifest is not UTF-8.
    """
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
        manifest_name = f"{root}/Cargo.toml"
        if manifest_name not in names:
            raise QualificationError(f"archive lacks {manifest_name}")
        _reject_fixtures(names, root)
        member = tar.getmember(manifest_name)
        extracted = tar.extractfile(member)
        if extracted is None:
            raise QualificationError(f"cannot read {manifest_name}")
        manifest_text = extracted.read().decode("utf-8")
        return manifest_text


def verify_dependencies(manifest: dict) -> None:
    """Require Diesel 2.4, async 0.10 and both default backends.

    Parameters
    ----------
    manifest : dict
        Parsed Cargo manifest.

    Raises
    ------
    QualificationError
        A dependency line or exact default feature list differs.
    """
    dependencies = manifest.get("dependencies", {})
    if dependencies.get("diesel", {}).get("version") != "2.4":
        raise QualificationError("packaged manifest must require Diesel 2.4")
    if dependencies.get("diesel-async", {}).get("version") != "0.10":
        raise QualificationError("packaged manifest must require diesel-async 0.10")
    features = manifest.get("features", {})
    if features.get("default") != ["sqlite", "postgres"]:
        raise QualificationError("packaged manifest changed the default features")


def inspect_archive(
    archive: Path, expected_name: str, expected_version: str
) -> tuple[str, str]:
    """Validate archive identity and return manifest text and SHA-256.

    Parameters
    ----------
    archive : pathlib.Path
        Cargo package archive.
    expected_name : str
        Expected package name.
    expected_version : str
        Expected package version.

    Returns
    -------
    tuple[str, str]
        Manifest text and lowercase hexadecimal digest.

    Raises
    ------
    QualificationError
        Identity, Rust 1.88 MSRV, dependency, feature, or exclusion checks fail.
    tarfile.TarError
        The archive is malformed.
    tomllib.TOMLDecodeError
        The manifest is invalid TOML.
    OSError
        The archive cannot be read.
    """
    root = f"{expected_name}-{expected_version}"
    manifest_text = archive_manifest(archive, root)
    manifest = tomllib.loads(manifest_text)
    package = manifest.get("package", {})
    if package.get("name") != expected_name or package.get("version") != expected_version:
        raise QualificationError("packaged manifest has an unexpected identity")
    if package.get("rust-version") != "1.88":
        raise QualificationError("packaged manifest must declare rust-version 1.88")
    verify_dependencies(manifest)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    return manifest_text, digest

"""Protect the read-only boundaries of documentation and release queries.

The commands compose queries with separate generation and retention steps.
Compare disposable trees around each query so an accidental write is visible
even when a later operation would normally overwrite the same output.
"""

import sys
from pathlib import Path
from unittest.mock import Mock, call

import pytest
from release_cli_test import artifact, packaged, recorded, registry
from release_http_fakes import RegistryHTTP, version_metadata
from release_test_files import ReleaseFiles

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import test_documentation_contracts as entrypoint
from documentation_contracts.loader import load
from documentation_test_files import copy_documented_tree

__all__ = ["packaged", "recorded"]


def snapshot(root: Path) -> dict[Path, tuple[int, bytes | None]]:
    """Capture names, modification times and bytes under a disposable root.

    Parameters
    ----------
    root : Path
        Repository or release fixture to observe.

    Returns
    -------
    dict
        Relative paths mapped to modification time and optional file contents.
    """
    return {
        path.relative_to(root): (
            path.stat().st_mtime_ns,
            path.read_bytes() if path.is_file() else None,
        )
        for path in root.rglob("*")
    }


def test_documentation_queries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Load and validate real documents with only an injected Make resolver.

    Parameters
    ----------
    tmp_path : Path
        Parent of a disposable copy of the maintained inputs.
    monkeypatch : pytest.MonkeyPatch
        Refuse external Make processes during validation.
    """
    root = copy_documented_tree(tmp_path, ROOT)
    before = snapshot(root)
    process = Mock(side_effect=AssertionError("unexpected external command"))
    monkeypatch.setattr(entrypoint.subprocess, "run", process)
    resolver = Mock()
    examples = load(root)
    assert snapshot(root) == before, "loading must preserve the repository"
    assert entrypoint.validate(root, resolver) == examples, "validation lost examples"
    assert snapshot(root) == before, "validation must preserve the repository"
    assert resolver.call_args_list == [
        call(target) for target in ("check-fmt", "lint", "test")
    ], "only the documented targets may reach the resolver"
    process.assert_not_called()


def test_release_queries(
    tmp_path: Path, recorded: tuple[ReleaseFiles, dict[str, str]]
) -> None:
    """Observe every release query between retention and publication.

    Parameters
    ----------
    tmp_path : Path
        Directory containing the manifest, original package and retained copy.
    recorded : tuple
        Real CLI outputs and their validated candidate identity.
    """
    args, candidate = recorded
    archive = args.candidate.parent / artifact.filename(candidate)
    http = RegistryHTTP(version_metadata(candidate), archive.read_bytes())
    before = snapshot(tmp_path)
    assert artifact.read_candidate(args.candidate) == candidate, "identity changed"
    assert snapshot(tmp_path) == before, "reading identity must preserve files"
    checksum = registry.fetch_registry_checksum(candidate, http)
    assert checksum == candidate["sha256"], "registry checksum mismatch"
    assert snapshot(tmp_path) == before, "registry lookup must preserve files"
    artifact.inspect_archive(archive, candidate["version"], candidate["commit"])
    assert snapshot(tmp_path) == before, "inspection must not extract files"
    assert artifact.digest(archive) == checksum, "archive checksum mismatch"
    assert snapshot(tmp_path) == before, "digesting must preserve files"


@pytest.mark.parametrize("name", ["README.md", "Cargo.toml"])
def test_invalid_utf8(tmp_path: Path, name: str) -> None:
    """Reject invalid repository text before command resolution.

    Parameters
    ----------
    tmp_path : Path
        Parent of the disposable repository.
    name : str
        Maintained input to corrupt.
    """
    root = copy_documented_tree(tmp_path, ROOT)
    (root / name).write_bytes(b"\xff")
    resolver = Mock()
    with pytest.raises(UnicodeDecodeError):
        entrypoint.validate(root, resolver)
    resolver.assert_not_called()

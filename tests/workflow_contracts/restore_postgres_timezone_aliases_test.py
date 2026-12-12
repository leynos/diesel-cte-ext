"""Contract tests for the PostgreSQL timezone-alias repair.

The embedded PostgreSQL archive stores ``UTC`` and ``Etc/UTC`` as hard links to
``UCT``, and the extractor used by ``postgresql_embedded`` drops hard-link
members. Diesel's ``PgConnection::establish`` runs ``SET TIME ZONE 'UTC'``, so
the feature-isolation gate restores the aliases before any fixture connects.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "restore_postgres_timezone_aliases.py"
)
ZONE_BYTES = b"TZif2 UCT\x00UTC0"


def _run(*roots: Path) -> subprocess.CompletedProcess[str]:
    """Run the repair script over the given runtime roots."""
    command = [sys.executable, str(SCRIPT), *(str(root) for root in roots)]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def _runtime(root: Path) -> Path:
    """Create a fake versioned installation and return its timezone database."""
    timezone = root / "runtime" / "18.6.1" / "share" / "timezone"
    (timezone / "Etc").mkdir(parents=True)
    (timezone / "UCT").write_bytes(ZONE_BYTES)
    return timezone


def test_restores_both_aliases(tmp_path: Path) -> None:
    """A runtime that lost the hard-link members gains both aliases."""
    timezone = _runtime(tmp_path)

    result = _run(tmp_path)

    assert result.returncode == 0, result.stderr
    assert (timezone / "UTC").read_bytes() == ZONE_BYTES, "UTC alias content"
    assert (timezone / "Etc/UTC").read_bytes() == ZONE_BYTES, "Etc/UTC alias content"
    assert "timezone aliases restored: 2" in result.stdout, result.stdout


def test_is_idempotent_and_keeps_an_existing_alias(tmp_path: Path) -> None:
    """A second run writes nothing and never overwrites an existing alias."""
    timezone = _runtime(tmp_path)
    (timezone / "UTC").write_bytes(b"site-specific")

    first = _run(tmp_path)
    second = _run(tmp_path)

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert (timezone / "UTC").read_bytes() == b"site-specific", "existing alias kept"
    assert "timezone aliases restored: 1" in first.stdout, first.stdout
    assert "timezone aliases restored: 0" in second.stdout, second.stdout


def test_fails_without_a_timezone_database(tmp_path: Path) -> None:
    """A root with no share/timezone directory is rejected."""
    result = _run(tmp_path)

    assert result.returncode == 1, result.stdout
    assert "no share/timezone directory" in result.stderr, result.stderr


def test_fails_when_uct_is_missing(tmp_path: Path) -> None:
    """A timezone database without UCT no longer matches the archive layout."""
    timezone = _runtime(tmp_path)
    (timezone / "UCT").unlink()

    result = _run(tmp_path)

    assert result.returncode == 1, result.stdout
    assert "has no UCT zone" in result.stderr, result.stderr
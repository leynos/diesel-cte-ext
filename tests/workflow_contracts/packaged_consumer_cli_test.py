"""Verify the exit status and reports of the packaged-consumer CLI.

Call scripts/test_packaged_consumer.py's main function with the real
fixture templates and a stand-in for Cargo. Exercise the runner and archive
checks without fetching crates or compiling a second copy of the library.
"""

from __future__ import annotations

import shlex
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# E402 keeps the uninstalled CLI importable from the contract suite.
sys.path.insert(0, str(ROOT / "scripts"))
from test_packaged_consumer import main  # noqa: E402


@pytest.fixture
def checkout() -> Iterator[Path]:
    """Keep package outputs private while allowing Git to probe the checkout."""
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as directory:
        root = Path(directory)
        shutil.copy2(ROOT / "Cargo.toml", root)
        fixtures = Path("tests/packaged_consumer")
        shutil.copytree(ROOT / fixtures, root / fixtures)
        yield root


@pytest.mark.parametrize(
    "scenario,status,expected",
    [
        ("success", 0, "postgres-baseline: PASS"),
        (
            "wrong-test",
            1,
            "postgres-baseline: FAIL postgres-baseline: expected tests::builds_postgres_recursive_cte_sql",
        ),
        ("missing-archive", 1, "FAILED: cargo package did not create"),
    ],
)
def test_main_reports_qualification_outcome(
    checkout: Path, scenario: str, status: int, expected: str
) -> None:
    """Distinguish a rejected case from an error before consumer execution."""
    launcher = shlex.join(
        [
            sys.executable,
            str(Path(__file__).with_name("fake_consumer_cargo.py")),
            scenario,
        ]
    )
    reports = checkout / "reports"
    result = main(
        [
            "--repo-root",
            str(checkout),
            "--cargo",
            launcher,
            "--diagnostics-dir",
            str(reports),
        ]
    )
    summaries = list(reports.glob("*/summary.txt"))
    assert len(summaries) == 1, f"expected one report for {scenario}, got {summaries}"
    summary = summaries[0].read_text(encoding="utf-8")
    assert result == status, (
        f"unexpected exit status {result} for {scenario}: {summary}"
    )
    assert expected in summary, f"missing {expected!r} in {summary}"
    if scenario != "missing-archive":
        for name in ("sqlite-baseline", "sqlite-bundled"):
            assert f"{name}: PASS" in summary, f"missing SQLite result in {summary}"

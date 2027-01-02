"""Verify the exit status and reports of the packaged-consumer CLI.

Call scripts/test_packaged_consumer.py's main function with the real
fixture templates and a stand-in for Cargo. Exercise the runner and archive
checks without fetching crates or compiling a second copy of the library.
"""

from __future__ import annotations

import os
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


POSTGRES_URL = "postgresql://packaged_consumer:packaged_consumer@127.0.0.1:5432/packaged_consumer"
PASSING_CASES = (
    "sqlite-baseline",
    "sqlite-bundled",
    "postgres-baseline",
    "sqlite-async",
    "postgres-async",
)


def _assert_all_cases_pass(summary: str) -> None:
    """Require a pass line for every consumer in a successful run."""
    for name in PASSING_CASES:
        assert f"{name}: PASS" in summary, f"missing {name} result in {summary}"


def _assert_no_case_result(summary: str) -> None:
    """Require a preflight refusal to stop before any consumer reports."""
    for name in PASSING_CASES:
        for status in ("PASS", "FAIL"):
            assert f"{name}: {status}" not in summary, (
                f"a missing URL must fail before packaging or consumers: {summary}"
            )


@pytest.mark.parametrize(
    "scenario,status,expected",
    [
        ("success", 0, "postgres-async: PASS"),
        (
            "wrong-test",
            1,
            "postgres-baseline: FAIL postgres-baseline: expected "
            "tests::recursive_sequence_returns_rows",
        ),
        ("missing-archive", 1, "FAILED: cargo package did not create"),
        (
            "test-failure",
            1,
            "postgres-baseline: cargo test failed with status 1",
        ),
        (
            "test-skipped",
            1,
            "postgres-baseline: expected tests::recursive_sequence_returns_rows to pass",
        ),
        (
            "success",
            1,
            "postgres-baseline: PACKAGED_CONSUMER_POSTGRES_URL must name the "
            "disposable PostgreSQL test database",
        ),
    ],
)
def test_main_reports_qualification_outcome(
    checkout: Path, scenario: str, status: int, expected: str
) -> None:
    """Distinguish a rejected case from an error before consumer execution.

    Parameters
    ----------
    checkout : Path
        Temporary checkout holding the manifest and fixture templates.
    scenario : str
        Fake Cargo scenario to execute.
    status : int
        Expected process exit status.
    expected : str
        Diagnostic fragment the summary must contain.
    """
    launcher = shlex.join(
        [
            sys.executable,
            str(Path(__file__).with_name("fake_consumer_cargo.py")),
            scenario,
        ]
    )
    reports = checkout / "reports"
    environment = {**os.environ, "PACKAGED_CONSUMER_POSTGRES_URL": POSTGRES_URL}
    missing_url = expected.startswith("postgres-baseline: PACKAGED_CONSUMER_POSTGRES_URL")
    if missing_url:
        environment.pop("PACKAGED_CONSUMER_POSTGRES_URL")
    result = main(
        [
            "--repo-root",
            str(checkout),
            "--cargo",
            launcher,
            "--diagnostics-dir",
            str(reports),
        ],
        environ=environment,
    )
    summaries = list(reports.glob("*/summary.txt"))
    assert len(summaries) == 1, f"expected one report for {scenario}, got {summaries}"
    summary = summaries[0].read_text(encoding="utf-8")
    assert result == status, (
        f"unexpected exit status {result} for {scenario}: {summary}"
    )
    assert expected in summary, f"missing {expected!r} in {summary}"
    if missing_url:
        _assert_no_case_result(summary)
    elif scenario == "success":
        _assert_all_cases_pass(summary)

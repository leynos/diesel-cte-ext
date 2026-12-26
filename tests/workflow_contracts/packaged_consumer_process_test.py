"""Exercise packaged_consumer_process through real subprocess pipes.

Check output limits, deadlines and cleanup, then verify that CargoRunner
in packaged_consumer_runner rejects incomplete output and saves bounded logs."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
# E402 is necessary because the uninstalled gate modules live outside the test path.
sys.path.insert(0, str(SCRIPTS))

from packaged_consumer_checks import QualificationError  # noqa: E402
from packaged_consumer_process import (  # noqa: E402
    ProcessLimits,
    ProcessRequest,
    run_bounded,
)
from packaged_consumer_runner import CargoRunner  # noqa: E402


def _request(source: str, directory: Path) -> ProcessRequest:
    """Run an isolated Python program using an injected child environment."""
    return ProcessRequest([sys.executable, "-c", source], directory, dict(os.environ))


@pytest.mark.parametrize("exit_code", [0, 7])
def test_retains_both_streams_and_exit_status(tmp_path: Path, exit_code: int) -> None:
    """A normal child returns complete independent stdout, stderr and status."""
    source = f"import sys; print('rows'); print('diagnostic', file=sys.stderr); sys.exit({exit_code})"
    output = run_bounded(_request(source, tmp_path))
    assert output.failure is None, output
    assert output.completed.returncode == exit_code, output
    assert output.completed.stdout == "rows\n", output
    assert output.completed.stderr == "diagnostic\n", output


@pytest.mark.parametrize("descriptor", [1, 2])
def test_flood_fails_with_bounded_retention(tmp_path: Path, descriptor: int) -> None:
    """An unlimited producer on either pipe cannot accumulate retained output."""
    source = f"import os\nwhile True: os.write({descriptor}, b'x' * 65536)"
    output = run_bounded(_request(source, tmp_path), ProcessLimits(output_bytes=1024))
    assert output.failure == f"{('stdout', 'stderr')[descriptor - 1]} exceeded 1024 bytes", output
    assert output.completed.returncode != 0, output
    assert len(output.completed.stdout.encode()) <= 1024, output
    assert len(output.completed.stderr.encode()) <= 1024, output


def test_timeout_cleans_descendant_holding_output_pipe(tmp_path: Path) -> None:
    """The deadline covers inherited pipes after the immediate child exits."""
    source = (
        "import subprocess, sys\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(child.pid, flush=True)\n"
    )
    output = run_bounded(
        _request(source, tmp_path), ProcessLimits(timeout_seconds=1, cleanup_seconds=2)
    )
    assert output.failure == "subprocess deadline exceeded while draining output", output
    descendant = int(output.completed.stdout.strip())
    status_path = Path(f"/proc/{descendant}/stat")
    deadline = time.monotonic() + 2
    while True:
        try:
            state = status_path.read_text().split()[2]
        except FileNotFoundError:
            break
        if state == "Z":
            break
        assert time.monotonic() < deadline, "owned descendant should exit after group cleanup"
        time.sleep(0.01)


@pytest.mark.parametrize("descriptor", [1, 2])
def test_cargo_runner_rejects_oversize_success_output(tmp_path: Path, descriptor: int) -> None:
    """Tree and test callers cannot accept a result whose output was truncated."""
    source = f"import os; os.write({descriptor}, b'x' * (512 * 1024))"
    runner = CargoRunner([sys.executable, "-c", source], tmp_path, dict(os.environ))
    log_path = tmp_path / "cargo.log"
    with pytest.raises(QualificationError, match="exceeded"):
        runner.run([], log_path, "cargo tree/test")
    assert log_path.stat().st_size <= 256 * 1024, "diagnostic log must remain bounded"
    assert "exceeded" in log_path.read_text(), "log must identify incomplete collection"


def test_read_error_fails_closed_and_reaps_child(tmp_path: Path) -> None:
    """An I/O failure cannot become a successful command result."""

    def reject_read(_descriptor: int, _count: int) -> bytes:
        """Simulate a collector read failure after spawning its owned child."""
        raise OSError("read failure")

    source = "import time; print('ready', flush=True); time.sleep(60)"
    output = run_bounded(
        _request(source, tmp_path), ProcessLimits(timeout_seconds=5), read=reject_read
    )
    assert output.failure == "output collection failed: read failure", output
    assert output.completed.returncode != 0, output


def test_deadline_still_applies_after_both_pipes_close(tmp_path: Path) -> None:
    """Closing output cannot let a child outlive the execution deadline."""
    source = "import os, time; os.close(1); os.close(2); time.sleep(60)"
    output = run_bounded(_request(source, tmp_path), ProcessLimits(timeout_seconds=0.5))
    assert output.failure == "subprocess deadline exceeded after output closed", output
    assert output.completed.returncode != 0, output

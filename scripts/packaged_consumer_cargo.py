"""Run bounded Cargo commands for packaged-consumer qualification.

The CLI in scripts/test_packaged_consumer.py and the runner use CargoRunner to
bind Cargo to an external consumer directory and injected child environment.
Each invocation writes a bounded diagnostic log and rejects truncated output.
"""

from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from packaged_consumer_checks import (
    MAX_LOG_BYTES,
    PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE,
    QualificationError,
    bounded,
)
from packaged_consumer_redaction import redact
from packaged_consumer_process import ProcessOutput, ProcessRequest, run_bounded


def _log_text(
    argv: list[str],
    cwd: Path,
    result: subprocess.CompletedProcess[str],
    secret: str,
) -> str:
    """Format a bounded diagnostic record for one command."""
    return (
        f"command: {shlex.join(argv)}\n"
        f"cwd: {cwd}\n"
        f"status: {result.returncode}\n"
        f"stdout:\n{redact(result.stdout, secret)}\n"
        f"stderr:\n{redact(result.stderr, secret)}\n"
    )


@dataclass(frozen=True)
class CargoRunner:
    """Run commands in a fixed directory and injected environment.

    Parameters
    ----------
    command : list[str]
        Executable and leading arguments used for each command.
    cwd : pathlib.Path
        Directory in which every child process starts.
    env : dict[str, str]
        Complete environment passed to each child process.
    """

    command: list[str]
    cwd: Path
    env: dict[str, str]

    def _execute(self, args: list[str]) -> ProcessOutput:
        """Capture a bounded result without interpreting the exit status."""
        return run_bounded(ProcessRequest([*self.command, *args], self.cwd, self.env))

    def run(
        self, args: list[str], log_path: Path, label: str
    ) -> subprocess.CompletedProcess[str]:
        """Run a command and write its bounded diagnostic log.

        Parameters
        ----------
        args : list[str]
            Arguments appended to the configured command.
        log_path : pathlib.Path
            Destination for command details and retained output.
        label : str
            Human-readable operation name included in failures.

        Returns
        -------
        subprocess.CompletedProcess[str]
            Completed command with independently bounded output streams.

        Raises
        ------
        QualificationError
            If collection exceeds its byte or time limit, or the command exits
            unsuccessfully. Truncated output is never accepted as success.
        OSError
            If the process cannot start or the log cannot be created or written.
        """
        output = self._execute(args)
        secret = self.env.get(PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE, "")
        _save_log(log_path, self.cwd, output, secret)
        result = output.completed
        if output.failure is not None or result.returncode != 0:
            detail = bounded(
                redact(f"{result.stdout}\n{result.stderr}", secret), 16 * 1024
            )
            raise QualificationError(
                f"{label} failed with status {result.returncode} "
                f"({output.failure}); see {log_path}\n{detail}"
            )
        return result


def _save_log(
    path: Path, cwd: Path, output: ProcessOutput, secret: str
) -> None:
    """Preserve bounded evidence even for a failed process."""
    result = output.completed
    text = _log_text(result.args, cwd, result, secret)
    text += f"\ncollection failure: {output.failure}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bounded(text, MAX_LOG_BYTES), encoding="utf-8")

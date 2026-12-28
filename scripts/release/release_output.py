"""Append release decisions to GitHub workflow output files.

The command layer uses this adapter for action outputs and readable operational
messages. Explicit summary paths keep GitHub environment lookup in the CLI and
allow tests to observe log and summary writes without touching runner files.
"""

import sys
from pathlib import Path


def write_action(path: Path, action: str, version: str) -> None:
    """Append a publication decision to the GitHub output file.

    Parameters
    ----------
    path : Path
        Existing output file whose other job outputs must be preserved.
    action : str
        Publication decision produced by the registry policy.
    version : str
        Validated package version for downstream jobs.

    Raises
    ------
    OSError
        The workflow output could not be appended.
    """
    with path.open("a", encoding="utf-8") as output:
        output.write(f"action={action}\nversion={version}\n")


def report_decision(message: str, *, summary_path: Path | None = None) -> None:
    """Emit a decision line to stderr and an explicitly selected step summary.

    Parameters
    ----------
    message : str
        Bounded release decision text without credentials or archive digests.
    summary_path : Path | None
        Workflow summary file to append, or None to emit only the log line.

    Raises
    ------
    OSError
        The requested step-summary file cannot be appended.
    """
    print(message, file=sys.stderr)
    if summary_path is not None:
        with summary_path.open("a", encoding="utf-8") as summary:
            summary.write(message + "\n")

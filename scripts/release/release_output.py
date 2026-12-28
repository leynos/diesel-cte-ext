"""Append release decisions to GitHub workflow output files."""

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

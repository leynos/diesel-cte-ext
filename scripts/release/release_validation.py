"""Shared release identity and validation rules without file or network adapters."""

from dataclasses import dataclass

NAME = "diesel-cte-ext"
LIMIT = 32 * 1024 * 1024


@dataclass(frozen=True)
class ReleaseIdentity:
    """Bind a release operation to its source commit and tag.

    Parameters
    ----------
    commit : str
        Expected full source revision.
    tag : str
        Matching version tag, or empty for a rehearsal.
    """

    commit: str
    tag: str


def require(condition: bool, reason: str) -> None:
    """Reject a failed release invariant.

    Parameters
    ----------
    condition : bool
        Invariant that must hold.
    reason : str
        Diagnostic for a failed invariant.

    Raises
    ------
    ValueError
        The required invariant does not hold.
    """
    if not condition:
        raise ValueError(reason)

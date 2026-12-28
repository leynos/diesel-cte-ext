"""Validate the single-crate Lading archive-summary grammar.

The release-package workflow calls check-rehearsal through release_candidate
to prove Lading checked the intended archive. Reject missing, duplicate and
foreign outcomes before the protected publication job can start.
"""

from release_validation import NAME, require


def rehearsal(candidate: dict[str, str], report: str) -> None:
    """Reject missing, duplicate, or unverified Lading archive outcomes.

    Parameters
    ----------
    candidate : dict[str, str]
        Expected package version for the archive summary.
    report : str
        Captured Lading archive summary.

    Raises
    ------
    ValueError
        The archive summary is missing, repeated, or does not verify the candidate.
    """
    lines = report.splitlines()
    headers = [
        i for i, line in enumerate(lines) if line.startswith("Archive checks against ")
    ]
    require(len(headers) == 1, "expected one Lading archive summary")
    rows = []
    for line in lines[headers[0] + 1 :]:
        if not line.startswith("- "):
            break
        rows.append(line)
    prefix = f"- {NAME} {candidate['version']}: "
    accepted = [
        "verified (dry-run publish archive matches)",
        "already published and identical (skipping cargo publish)",
    ]
    require(
        len(rows) == 1 and rows[0] in [prefix + result for result in accepted],
        "Lading must verify exactly the candidate archive",
    )

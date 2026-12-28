"""Exercise the complete single-crate Lading report acceptance boundary.

Feed representative Lading sections into release_rehearsal to check that
the reusable packaging job accepts only one matching archive outcome.
Generated cases in release_candidate_properties_test complement these examples.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/release"))
import release_rehearsal as rehearsal

HEADER = "Archive checks against expected\n"
VERIFIED = "- diesel-cte-ext 0.4.0-beta1: verified (dry-run publish archive matches)\n"
PUBLISHED = "- diesel-cte-ext 0.4.0-beta1: already published and identical (skipping cargo publish)\n"


@pytest.mark.parametrize(
    "report,accepted",
    [
        (HEADER + VERIFIED, True),
        (HEADER + PUBLISHED, True),
        (HEADER, False),
        (VERIFIED, False),
        (HEADER + HEADER + VERIFIED, False),
        (HEADER + VERIFIED * 2, False),
        (HEADER + "- diesel-cte-ext 0.4.0-beta1: unverified\n", False),
        (HEADER + VERIFIED.replace("0.4.0-beta1", "0.3.0"), False),
    ],
)
def test_lading_report(report: str, accepted: bool) -> None:
    """Only one verified outcome for the exact candidate version qualifies."""
    candidate = {"version": "0.4.0-beta1"}
    if accepted:
        rehearsal.rehearsal(candidate, report)
    else:
        with pytest.raises(ValueError):
            rehearsal.rehearsal(candidate, report)

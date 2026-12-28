"""Supply shared pytest inputs for the workflow contract suite.

The release CLI, publication and registry tests each receive a fresh, valid
identity. Tests may mutate that identity without affecting the next case.
"""

import pytest
from release_test_files import COMMIT, VERSION


@pytest.fixture
def candidate() -> dict[str, str]:
    """Build a tagged single-crate identity.

    Returns
    -------
    dict[str, str]
        Synthetic candidate suitable for the release validators.
    """
    return {
        "name": "diesel-cte-ext",
        "version": VERSION,
        "tag": f"v{VERSION}",
        "commit": COMMIT,
        "sha256": "b" * 64,
    }

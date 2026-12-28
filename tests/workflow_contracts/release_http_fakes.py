"""Controlled registry HTTP responses for release command and guard tests.

The release CLI and registry suites inject RegistryHTTP in place of urlopen
to simulate absent, conflicting and matching versions. Request records let
tests check which queries were made before a refusal.
"""

import io
import json
from dataclasses import dataclass, field
from urllib.error import HTTPError
from urllib.request import Request


def version_metadata(candidate: dict[str, str]) -> dict[str, object]:
    """Construct the public version metadata for a qualified candidate.

    Parameters
    ----------
    candidate : dict[str, str]
        Expected package version, name and archive digest.

    Returns
    -------
    dict[str, object]
        Unyanked registry metadata with the candidate checksum.
    """
    return {
        "crate": candidate["name"],
        "num": candidate["version"],
        "yanked": False,
        "checksum": candidate["sha256"],
    }


@dataclass
class RegistryHTTP:
    """Serve registry responses and record transport observations.

    Parameters
    ----------
    metadata : dict[str, object] | None
        Public version metadata, or None to respond with HTTP 404.
    archive : bytes
        Bytes served by the public archive endpoint.
    requests : list[tuple[str, float]]
        Observed request URLs and timeout budgets.
    """

    metadata: dict[str, object] | None
    archive: bytes = b""
    requests: list[tuple[str, float]] = field(default_factory=list)

    def __call__(self, request: Request, *, timeout: float) -> io.BytesIO:
        """Serve the controlled response without accessing the network."""
        self.requests.append((request.full_url, timeout))
        if request.full_url.startswith("https://crates.io/api/v1/"):
            if self.metadata is None:
                raise HTTPError(request.full_url, 404, "not found", {}, None)
            return io.BytesIO(json.dumps({"version": self.metadata}).encode())
        return io.BytesIO(self.archive)

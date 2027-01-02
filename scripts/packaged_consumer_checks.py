"""Pure checks and case definitions for the packaged-consumer gate.

The qualification gate packages ``diesel-cte-ext`` and builds fresh resolver-2
consumers from the resulting archive. This module holds the error type, case
definitions and diagnostic truncation helper shared by the runner and graph
verifier.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from urllib.parse import unquote, urlsplit

MAX_LOG_BYTES = 256 * 1024
PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE = "PACKAGED_CONSUMER_POSTGRES_URL"


class QualificationError(Exception):
    """Indicate a failed package, graph, manifest, or runtime contract.

    Raises
    ------
    QualificationError
        A qualification assertion failed.
    """


@dataclasses.dataclass(frozen=True)
class CaseSpec:
    """Describe one consumer fixture.

    Parameters
    ----------
    name : str
        Fixture directory name.
    backend : str
        ``sqlite`` or ``postgres``.
    bundled : bool
        Whether SQLite uses bundled native sources.
    expected_test : str
        Test that must pass in the fixture.
    is_async : bool, default=False
        Whether the fixture enables the extension's ``async`` feature.
    """

    name: str
    backend: str
    bundled: bool
    expected_test: str
    is_async: bool = False


CASES = (
    CaseSpec(
        "sqlite-baseline",
        "sqlite",
        False,
        "tests::recursive_sequence_returns_rows",
    ),
    CaseSpec(
        "sqlite-bundled",
        "sqlite",
        True,
        "tests::recursive_sequence_returns_rows",
    ),
    CaseSpec(
        "postgres-baseline",
        "postgres",
        False,
        "tests::recursive_sequence_returns_rows",
    ),
    CaseSpec(
        "sqlite-async",
        "sqlite",
        False,
        "tests::recursive_sequence_returns_rows",
        is_async=True,
    ),
    CaseSpec(
        "postgres-async",
        "postgres",
        False,
        "tests::recursive_sequence_returns_rows",
        is_async=True,
    ),
)


def require_postgres_url(
    environ: dict[str, str] | Mapping[str, str], case: CaseSpec
) -> str:
    """Return the explicit test database URL or reject a missing value.

    Parameters
    ----------
    environ : mapping of str to str
        Environment supplied to the qualification run.
    case : CaseSpec
        PostgreSQL fixture requiring the service.

    Returns
    -------
    str
        The configured ``PACKAGED_CONSUMER_POSTGRES_URL`` value.

    Raises
    ------
    QualificationError
        If the variable is absent or empty.
    """
    value = environ.get(PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE, "").strip()
    if not value:
        raise QualificationError(
            f"{case.name}: {PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE} must name the "
            "disposable PostgreSQL test database"
        )
    return value


def redact(text: str, secret: str) -> str:
    """Replace every occurrence of a non-empty secret value.

    Connection URLs may also appear echoed as just their credential component,
    such as the password libpq names when it rejects a percent-encoded token,
    so a URL secret redacts its full value and its userinfo or query password
    components.

    Parameters
    ----------
    text : str
        Diagnostic text that may echo child output.
    secret : str
        Sensitive value to remove; an empty value leaves text unchanged.

    Returns
    -------
    str
        Text with the secret replaced by ``[redacted]``.
    """
    if not secret:
        return text
    redacted = text.replace(secret, "[redacted]")
    for component in _credential_components(secret):
        redacted = redacted.replace(component, "[redacted]")
    return redacted


def _query_password_pairs(secret: str) -> tuple[str, ...]:
    """Return raw and decoded values for ``password`` query parameters."""
    return tuple(
        form
        for fragment in urlsplit(secret).query.split("&")
        for form in _password_query_forms(fragment)
    )


def _password_query_forms(fragment: str) -> tuple[str, ...]:
    """Return the password spellings carried by one query fragment."""
    key, separator, raw = fragment.partition("=")
    if not _is_password_value(key, separator, raw):
        return ()
    decoded = unquote(raw)
    # libpq may echo either the URL spelling or its decoded form.
    return (raw, decoded) if decoded != raw else (raw,)


def _is_password_value(key: str, separator: str, raw: str) -> bool:
    """Return whether a query fragment names a non-empty password."""
    if not (separator and raw):
        return False
    # libpq decodes parameter names before matching; keep the raw key too.
    return unquote(key).lower() == "password"


def _credential_components(secret: str) -> tuple[str, ...]:
    """Return password forms embedded in a connection URL."""
    # libpq may echo the raw credential text from a rejected URL, and may
    # decode percent escapes before quoting it. Redacting both forms keeps
    # either error from retaining the password.
    try:
        password = urlsplit(secret).password
    except ValueError:
        return ()
    userinfo = _password_forms(password)
    return tuple(dict.fromkeys((*userinfo, *_query_password_pairs(secret))))


def _password_forms(password: str | None) -> tuple[str, ...]:
    """Return the raw and decoded forms of a userinfo password."""
    if not password:
        return ()
    decoded = unquote(password)
    return (password, decoded) if decoded != password else (password,)


def bounded(text: str, limit: int = MAX_LOG_BYTES) -> str:
    """Truncate UTF-8 text to a byte budget while retaining both ends.

    Parameters
    ----------
    text : str
        Diagnostic text.
    limit : int
        Maximum encoded byte count.

    Returns
    -------
    str
        Original text when it fits, otherwise head, marker and tail.
    """
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text
    marker = b"\n... [truncated] ...\n"
    if limit <= len(marker):
        return marker[:max(0, limit)].decode("ascii")
    budget = limit - len(marker)
    head = encoded[: budget // 8]
    tail = encoded[-(budget - budget // 8) :]
    return (head + marker + tail).decode("utf-8", errors="ignore")

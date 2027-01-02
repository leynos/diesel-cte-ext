"""Pure checks and case definitions for the packaged-consumer gate.

The qualification gate packages ``diesel-cte-ext`` and builds fresh resolver-2
consumers from the resulting archive. This module holds the error type, case
definitions and diagnostic truncation helper shared by the runner and graph
verifier.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping
from urllib.parse import unquote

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
    pattern = "|".join(
        re.escape(component) for component in _credential_components(secret)
    )
    return re.sub(pattern, "[redacted]", text)


def _credential_components(secret: str) -> tuple[str, ...]:
    """Return the URL and its password forms, longest first."""
    # libpq may echo the raw credential text from a rejected URL, and may
    # decode percent escapes before quoting it. Rust's Debug formatting also
    # escapes backslashes, quotes and control characters. Matching the
    # longest form first keeps overlapping userinfo and query passwords from
    # leaking.
    forms = [
        secret,
        *_userinfo_password_forms(secret),
        *_query_password_forms(secret),
    ]
    escaped = [_debug_escaped(form) for form in forms]
    return tuple(sorted(set(forms + escaped) - {""}, key=len, reverse=True))


def _debug_escaped(form: str) -> str:
    """Return the Rust ``Debug``-escaped spelling of a credential form."""
    replacements = {
        "\\": "\\\\",
        '"': '\\"',
        "\n": "\\n",
        "\r": "\\r",
        "\t": "\\t",
        "\0": "\\0",
    }
    chars = []
    for char in form:
        if char in replacements:
            chars.append(replacements[char])
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            chars.append(f"\\u{{{ord(char):x}}}")
        else:
            chars.append(char)
    return "".join(chars)


def _uri_remainder(secret: str) -> str | None:
    """Return the text after a URI scheme separator, if present."""
    _, separator, remainder = secret.partition("://")
    return remainder if separator else None


def _authority_span(remainder: str) -> int:
    """Return the end of the authority before any path title separator."""
    return remainder.find("/") if "/" in remainder else len(remainder)


def _userinfo_end(remainder: str) -> int:
    """Return the index just after the userinfo, or zero without one."""
    authority = remainder[:_authority_span(remainder)]
    at = authority.find("@")
    return at + 1 if at >= 0 else 0


def _userinfo_password_forms(secret: str) -> tuple[str, ...]:
    """Return password forms from the authority userinfo."""
    remainder = _uri_remainder(secret)
    if remainder is None:
        return ()
    # libpq reads the password up to the first `@` in the authority, without
    # treating a raw `?` or `#` before it as a delimiter.
    end = _userinfo_end(remainder)
    _, colon, password = remainder[:end].rpartition("@")[0].partition(":")
    return _password_forms(password) if colon else ()


def _query_password_forms(secret: str) -> tuple[str, ...]:
    """Return password forms from the query text after ``?``."""
    remainder = _uri_remainder(secret)
    if remainder is None:
        return ()
    # A `?` before the first `@` in the authority belongs to the userinfo
    # password; only a later `?` starts the query.
    _, separator, query = remainder[_userinfo_end(remainder) :].partition("?")
    if not (separator and query):
        return ()
    return tuple(
        form for fragment in query.split("&") for form in _password_query_forms(fragment)
    )


def _password_query_forms(fragment: str) -> tuple[str, ...]:
    """Return the password spellings carried by one query fragment."""
    key, separator, raw = fragment.partition("=")
    if not _is_password_value(key, separator, raw):
        return ()
    return _password_forms(raw)


def _is_password_value(key: str, separator: str, raw: str) -> bool:
    """Return whether a query fragment names a non-empty password."""
    if not (separator and raw):
        return False
    # libpq decodes parameter names before matching; keep the raw key too.
    return unquote(key).lower() == "password"


def _password_forms(password: str) -> tuple[str, ...]:
    """Return the raw and decoded forms of a password."""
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

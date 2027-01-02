"""Redact credentials from packaged-consumer diagnostics.

The packaged-consumer gate retains logs from child Cargo commands. PostgreSQL
connection URLs and the password forms that libpq or Rust's ``Debug`` output
can echo must be removed before those logs or failure summaries are written.
"""

from __future__ import annotations

import re
from urllib.parse import unquote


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

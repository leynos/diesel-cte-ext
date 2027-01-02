"""Unit tests for packaged-consumer diagnostic redaction.

The packaged-consumer gate retains bounded command logs and failure summaries;
these tests verify that connection URLs, their password components, and Rust
Debug-escaped spellings are redacted before any diagnostic is written.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
# E402 is necessary because the uninstalled gate modules live outside the test path.
sys.path.insert(0, str(SCRIPTS))

from packaged_consumer_checks import (  # noqa: E402
    PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE,
    QualificationError,
)
from packaged_consumer_redaction import redact  # noqa: E402


def test_redact_removes_secret_values_and_ignores_empty() -> None:
    """Retained diagnostics must not echo the PostgreSQL service URL."""
    url = "postgresql://user:secret@127.0.0.1:5432/db"
    assert redact(f"connect {url} failed", url) == "connect [redacted] failed", (
        "every secret occurrence must be replaced"
    )
    assert redact("invalid token: secret", url) == "invalid token: [redacted]", (
        "the password component alone must also be replaced"
    )
    assert redact("plain", "") == "plain", "an empty secret leaves text unchanged"
    assert redact("plain", "postgresql://user@127.0.0.1/db") == "plain", (
        "a URL without a password leaves text unchanged"
    )
    malformed = "postgresql://user:pa%zzword@127.0.0.1:5432/db"
    assert redact('invalid percent-encoded token: "pa%zzword"', malformed) == (
        'invalid percent-encoded token: "[redacted]"'
    ), "a malformed URL password echoed alone must still be redacted"


@pytest.mark.parametrize(
    ("url", "echoes"),
    [
        ("postgresql://tester@127.0.0.1/test?password=pa%zz", ("pa%zz",)),
        (
            "postgresql://tester@127.0.0.1/test?password=pa%20word",
            ("pa%20word", "pa word"),
        ),
        ("postgresql://tester@127.0.0.1/test?%70assword=pa%zz", ("pa%zz",)),
        (
            "postgresql://tester@127.0.0.1/test?pass%77ord=pa%20word",
            ("pa%20word", "pa word"),
        ),
        (
            "postgresql://u:pa#ss%zz@localhost/db",
            ("pa#ss%zz",),
        ),
        (
            "postgresql://u@localhost/db?password=pa#ss%zz",
            ("pa#ss%zz",),
        ),
        (
            "postgresql://u:pa@localhost/db?password=pa%zzword",
            ("pa%zzword",),
        ),
        (
            "postgresql://user:p?ss%zz@localhost/db",
            ("p?ss%zz",),
        ),
        (
            "postgresql://user@localhost/db?password=p?ss%zz",
            ("p?ss%zz",),
        ),
        (
            "postgresql://user:p%3Fss%25word@localhost/db",
            ("p%3Fss%25word", "p?ss%word"),
        ),
        (
            "postgresql://u:pre?fix@localhost/db?password=secret%zz",
            ("secret%zz",),
        ),
        (
            "postgresql://u:pa\\ss%zz@localhost/db",
            ("pa\\ss%zz", "pa\\\\ss%zz"),
        ),
        (
            'postgresql://u:pa"ss%zz@localhost/db',
            ('pa"ss%zz', 'pa\\"ss%zz'),
        ),
        (
            "postgresql://u:pa\nss%zz@localhost/db",
            ("pa\nss%zz", "pa\\nss%zz"),
        ),
        (
            "postgresql://u:pa\tss%zz@localhost/db",
            ("pa\tss%zz", "pa\\tss%zz"),
        ),
        (
            "postgresql://u:pa\x01ss%zz@localhost/db",
            ("pa\x01ss%zz", "pa\\u{1}ss%zz"),
        ),
    ],
)
def test_redact_removes_query_password_forms(
    url: str, echoes: tuple[str, ...]
) -> None:
    """A query-string password is redacted in its raw and decoded forms.

    Parameters
    ----------
    url : str
        Connection URL carrying a plain or percent-encoded password.
    echoes : tuple[str, ...]
        Password spellings that a driver error can quote.
    """
    for echoed in echoes:
        assert redact(f'invalid token: "{echoed}"', url) == (
            'invalid token: "[redacted]"'
        ), f"password form {echoed!r} must be redacted"


def test_redact_replaces_overlapping_password_forms_once() -> None:
    """A shorter userinfo password must not mask a longer query password."""
    url = "postgresql://u:pa@localhost/db?password=pa%zzword"
    text = 'invalid percent-encoded token: "pa%zzword"'
    assert redact(text, url) == 'invalid percent-encoded token: "[redacted]"', (
        "overlapping password forms must be matched longest-first"
    )
    assert "%zzword" not in redact(text, url), (
        "no remainder of the query password may survive redaction"
    )


@pytest.mark.parametrize(
    ("url", "echoed_tokens"),
    [
        ("postgresql://user:secret@127.0.0.1:5432/db", ("secret",)),
        ("postgresql://tester@127.0.0.1/test?password=pa%zz", ("pa%zz",)),
        (
            "postgresql://tester@127.0.0.1/test?password=pa%20word",
            ("pa%20word", "pa word"),
        ),
        ("postgresql://u:pa#ss%zz@localhost/db", ("pa#ss%zz",)),
        ("postgresql://user:p?ss%zz@localhost/db", ("p?ss%zz",)),
        (
            "postgresql://u:pre?fix@localhost/db?password=secret%zz",
            ("secret%zz",),
        ),
        (
            "postgresql://u:pa\\ss%zz@localhost/db",
            ("pa\\ss%zz", "pa\\\\ss%zz"),
        ),
        (
            'postgresql://u:pa"ss%zz@localhost/db',
            ('pa"ss%zz', 'pa\\"ss%zz'),
        ),
        (
            "postgresql://u:pa\nss%zz@localhost/db",
            ("pa\nss%zz", "pa\\nss%zz"),
        ),
        (
            "postgresql://u:pa\x01ss%zz@localhost/db",
            ("pa\x01ss%zz", "pa\\u{1}ss%zz"),
        ),
        (
            "postgresql://u:pa@localhost/db?password=pa%zzword",
            ("pa%zzword",),
        ),
    ],
)
def test_cargo_runner_redacts_postgres_url_from_logs_and_errors(
    tmp_path: Path, url: str, echoed_tokens: tuple[str, ...]
) -> None:
    """A command that echoes its environment must not leak the URL or password.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory for the echo command and its log.
    url : str
        PostgreSQL connection URL supplied through the environment.
    echoed_tokens : tuple[str, ...]
        Password spellings the failing command prints.
    """
    from packaged_consumer_cargo import CargoRunner

    echo = tmp_path / "echo.py"
    printed = "".join(f"print({f'invalid token: {token}'!r})\n" for token in echoed_tokens)
    echo.write_text(
        f"import os, sys\nprint(os.environ['{PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE}'])\n"
        f"{printed}sys.exit(1)\n"
    )
    runner = CargoRunner(
        [sys.executable, str(echo)], tmp_path,
        {PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE: url},
    )
    log = tmp_path / "run.log"
    with pytest.raises(QualificationError) as caught:
        runner.run(["test"], log, "consumer")
    log_text = log.read_text()
    error_text = str(caught.value)
    assert url not in log_text, "retained logs must redact the URL"
    assert url not in error_text, "failure summaries must redact the URL"
    for token in echoed_tokens:
        assert token not in log_text, f"retained logs must redact {token!r}"
        assert token not in error_text, f"failure summaries must redact {token!r}"
    assert "[redacted]" in log_text, "redaction marker must appear in logs"
    assert "[redacted]" in error_text, "redaction marker must appear in errors"



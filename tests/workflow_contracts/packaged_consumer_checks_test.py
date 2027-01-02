"""Unit tests for the packaged-consumer qualification checks.

The checks parse Cargo's normal tree, reject dependency leaks and version
mismatches, rewrite fixture manifests, and inspect the packaged archive. These
tests exercise both accepted inputs and the plausible incorrect outputs each
check must reject, without invoking Cargo.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import hashlib
import io
import sys
import tarfile
import tomllib
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
# E402 is necessary because the uninstalled gate modules live outside the test path.
sys.path.insert(0, str(SCRIPTS))

from packaged_consumer_archive import inspect_archive, render_manifest  # noqa: E402
from packaged_consumer_checks import (  # noqa: E402
    CASES,
    PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE,
    QualificationError,
    bounded,
    redact,
    require_postgres_url,
)

from test_packaged_consumer import cargo_command  # noqa: E402

def _archive(tmp_path: Path, manifest: str, *extra: str) -> Path:
    """Create a minimal ``.crate`` archive with a normalized manifest."""
    path = tmp_path / "diesel-cte-ext-0.4.0.crate"
    with tarfile.open(path, "w:gz") as tar:
        payload = manifest.encode("utf-8")
        info = tarfile.TarInfo("diesel-cte-ext-0.4.0/Cargo.toml")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
        for member in extra:
            empty = tarfile.TarInfo(member)
            empty.size = 0
            tar.addfile(empty, io.BytesIO())
    return path


def _manifest() -> str:
    """Return a valid normalized packaged manifest."""
    return (
        '[package]\nname = "diesel-cte-ext"\nversion = "0.4.0"\n'
        'rust-version = "1.88"\n'
        '[dependencies.diesel]\nversion = "2.4"\n'
        '[dependencies.diesel-async]\nversion = "0.10"\noptional = true\n'
        '[features]\ndefault = ["sqlite", "postgres"]\n'
    )


def test_render_manifest_rewrites_path_and_exact_version() -> None:
    """The fixture's dependency points at the extracted archive and version."""
    template = (
        "[dependencies]\n"
        'diesel-cte-ext = { version = "=0.3.0", path = "../../..", '
        'features = ["sqlite"] }\n'
    )

    rendered = render_manifest(template, Path("/tmp/archive"), "0.4.0")

    assert 'version = "=0.4.0"' in rendered, rendered
    assert 'path = "/tmp/archive"' in rendered, rendered


def test_render_manifest_rejects_a_missing_dependency() -> None:
    """A template without the package dependency cannot be materialized."""
    with pytest.raises(QualificationError, match="diesel-cte-ext"):
        render_manifest("[dependencies]\ndiesel = \"2.4\"\n", Path("/tmp/a"), "0.4.0")


def test_inspect_archive_returns_hash_and_manifest(tmp_path: Path) -> None:
    """A clean candidate archive exposes its normalized manifest and digest."""
    archive = _archive(tmp_path, _manifest())

    manifest, digest = inspect_archive(archive, "diesel-cte-ext", "0.4.0")

    assert "rust-version = \"1.88\"" in manifest, manifest
    assert digest == hashlib.sha256(archive.read_bytes()).hexdigest(), digest


def test_inspect_archive_rejects_leaked_fixtures(tmp_path: Path) -> None:
    """Fixture directories must not enter the published archive."""
    archive = _archive(
        tmp_path,
        _manifest(),
        "diesel-cte-ext-0.4.0/tests/packaged_consumer/sqlite-baseline/src/lib.rs",
    )

    with pytest.raises(QualificationError, match="test fixture"):
        inspect_archive(archive, "diesel-cte-ext", "0.4.0")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('rust-version = "1.88"', 'rust-version = "1.86"', "rust-version"),
        ('version = "2.4"', 'version = "2"', "Diesel 2.4"),
        ('version = "0.10"', 'version = "0.9"', "diesel-async 0.10"),
        ('default = ["sqlite", "postgres"]', 'default = ["sqlite"]', "default"),
    ],
)
def test_inspect_archive_rejects_contract_changes(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    """The packaged manifest keeps its MSRV, dependency line, and defaults.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory for the candidate archive.
    old : str
        Manifest fragment to corrupt.
    new : str
        Replacement that must be rejected.
    message : str
        Diagnostic fragment identifying the contract.
    """
    archive = _archive(tmp_path, _manifest().replace(old, new, 1))

    with pytest.raises(QualificationError, match=message):
        inspect_archive(archive, "diesel-cte-ext", "0.4.0")


def test_require_postgres_url_rejects_missing_or_blank_value() -> None:
    """The disposable PostgreSQL service URL is mandatory for PostgreSQL cases."""
    postgres_case = CASES[2]
    configured = {PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE: "postgresql://db"}
    assert require_postgres_url(configured, postgres_case) == "postgresql://db", (
        "the configured URL must be returned"
    )
    blank = (
        {},
        {PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE: ""},
        {PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE: "  "},
    )
    for environment in blank:
        with pytest.raises(
            QualificationError, match=PACKAGED_CONSUMER_POSTGRES_URL_VARIABLE
        ):
            require_postgres_url(environment, postgres_case)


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


def test_bounded_keeps_head_and_tail() -> None:
    """Oversized diagnostics are truncated with a marker preserving both ends."""
    result = bounded("a" * 100 + "b" * 100, limit=64)

    assert len(result.encode()) == 64, result
    assert "truncated" in result, result
    assert result.startswith("a"), result
    assert result.endswith("b"), result


def test_relative_cargo_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A spaced launcher path remains usable from the extracted consumer."""
    monkeypatch.chdir(tmp_path)
    launcher = tmp_path / "custom cargo"
    launcher.touch()
    assert cargo_command(launcher.name) == [str(launcher)], (
        "spaced launcher must become absolute"
    )
    assert cargo_command("'custom cargo' +stable") == [str(launcher), "+stable"], (
        "quoted launcher must preserve the toolchain argument"
    )


@pytest.mark.parametrize("directory", ["ordinary", 'quote"here', r"back\slash", "emoji-🚀"])
def test_candidate_path_round_trip(directory: str) -> None:
    """The rendered dependency must preserve the exact extracted path.

    Parameters
    ----------
    directory : str
        Directory name with characters that need TOML escaping.
    """
    path = Path("/tmp") / directory
    template = '[dependencies]\ndiesel-cte-ext = { version = "=0.3.0", path = ".." }'
    dependency = tomllib.loads(render_manifest(template, path, "0.4.0"))["dependencies"]
    assert dependency["diesel-cte-ext"] == {
        "path": path.as_posix(), "version": "=0.4.0"
    }, dependency


def test_package_outputs_are_private(tmp_path: Path) -> None:
    """A second package operation must leave the first archive intact."""
    from packaged_consumer_runner import CargoRunner, package_candidate
    from test_packaged_consumer import _package_target, _publish_archive

    (tmp_path / "Cargo.toml").write_text(_manifest())
    template = _archive(tmp_path, _manifest())

    fake = tmp_path / "package.py"
    fake.write_text("""import os, shutil, sys
from pathlib import Path

assert sys.argv[2] == "package", sys.argv
template = Path(sys.argv[1])
output = Path(os.environ["CARGO_TARGET_DIR"]) / "package"
output.mkdir(parents=True, exist_ok=True)
shutil.copy2(template, output / template.name)
""")
    command = [sys.executable, str(fake), str(template)]
    runner = CargoRunner(command, tmp_path, {})
    first = package_candidate(runner, tmp_path, _package_target(tmp_path))
    second = package_candidate(runner, tmp_path, _package_target(tmp_path))
    _publish_archive(tmp_path, first.manifest, first.digest)
    assert first.archive != second.archive, "each run needs a private archive"
    assert hashlib.sha256(first.archive.read_bytes()).hexdigest() == first.digest, first
    assert (tmp_path / "package-sha256.txt").read_text().strip() == first.digest, first
    assert (tmp_path / "archive-manifest.toml").read_text() == _manifest(), first
    with pytest.raises(QualificationError, match="refusing to reuse"):
        package_candidate(runner, tmp_path, first.archive.parents[1])

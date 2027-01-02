"""Exercise packaged_consumer_runner and the test_packaged_consumer CLI.

Use the consumer_context and fake_consumer fixtures to exercise the runner.
Use real archives and packaged_consumer_archive manifest rendering to test
fixture isolation. Drive a fake Cargo launcher to verify rejection order,
compiler selection and the evidence captured for each case."""

from __future__ import annotations

import io
import shutil
import sys
import tarfile
import tomllib
from pathlib import Path
from dataclasses import replace

import pytest

# The qualification scripts run directly and are not an installed package.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import test_packaged_consumer as cli  # noqa: E402
from packaged_consumer_checks import CASES, QualificationError  # noqa: E402
from packaged_consumer_runner import (  # noqa: E402
    ConsumerContext,
    materialize_consumer,
    qualify_case,
)


@pytest.mark.parametrize(
    "manifest,expected",
    [
        (None, None),
        ("[toolchain]\n", None),
        ('[toolchain]\nchannel=""', None),
        ("[toolchain]\nchannel=123", None),
        ('[toolchain]\nchannel="1.88"', "1.88"),
    ],
)
def test_pinned_channel_handles_missing_and_valid_channels(
    tmp_path: Path, manifest: str | None, expected: str | None
) -> None:
    """Only a nonempty string channel establishes a checkout toolchain pin."""
    if manifest is not None:
        (tmp_path / "rust-toolchain.toml").write_text(manifest)
    assert cli.pinned_channel(tmp_path) == expected, (
        "channel selection must match the declared pin"
    )


def test_pinned_channel_preserves_invalid_toml_error(tmp_path: Path) -> None:
    """Malformed configuration must propagate its parse error."""
    (tmp_path / "rust-toolchain.toml").write_text("[toolchain")
    with pytest.raises(tomllib.TOMLDecodeError):
        cli.pinned_channel(tmp_path)


@pytest.mark.parametrize("custom_paths", [False, True])
def test_qualification_paths_preserves_previous_diagnostics(
    tmp_path: Path, custom_paths: bool
) -> None:
    """Defaults and explicit output paths allocate unique run directories."""
    argv = ["--repo-root", str(tmp_path), "--cargo", "special-cargo"]
    diagnostics = tmp_path / "target" / "packaged-consumer" / "diagnostics"
    target = tmp_path / "target" / "packaged-consumer" / "target"
    if custom_paths:
        diagnostics, target = tmp_path / "reports", tmp_path / "builds"
        argv += ["--diagnostics-dir", str(diagnostics), "--target-dir", str(target)]
    options, root, first, selected_target = cli.prepare_qualification_run(argv, "cargo", tmp_path)
    marker = first / "prior.txt"
    marker.write_text("previous evidence")
    _, _, second, _ = cli.prepare_qualification_run(argv, "cargo", tmp_path)
    assert root == tmp_path.resolve(), "the consumer must use the selected checkout"
    assert options.cargo == "special-cargo", "the Cargo override must be retained"
    assert first.parent == diagnostics.resolve(), (
        "diagnostics must use the chosen parent"
    )
    assert selected_target == target.resolve(), (
        "build output must use the chosen target"
    )
    assert first != second and second.is_dir(), (
        "each run needs a fresh diagnostics directory"
    )
    assert marker.read_text() == "previous evidence", (
        "a later run must preserve earlier diagnostics"
    )


@pytest.mark.parametrize(
    "selection",
    [
        (None, None, None),
        (None, "1.88", "1.88"),
        ("nightly", "1.88", "nightly"),
        ("", "1.88", "1.88"),
    ],
)
def test_consumer_environment_carries_toolchain_and_preserves_input(
    tmp_path: Path,
    selection: tuple[str | None, str | None, str | None],
) -> None:
    """An explicit toolchain wins over the pin, and environment input stays immutable."""
    ambient, pinned, expected = selection
    injected = {"CARGO_TERM_COLOR": "always", "SENTINEL": "kept"}
    if ambient is not None:
        injected["RUSTUP_TOOLCHAIN"] = ambient
    if pinned is not None:
        (tmp_path / "rust-toolchain.toml").write_text(
            f'[toolchain]\nchannel="{pinned}"'
        )
    original = dict(injected)
    result = cli._consumer_environment(tmp_path, injected)
    assert result.get("RUSTUP_TOOLCHAIN") == expected, (
        "external consumers must retain toolchain selection"
    )
    assert result["CARGO_TERM_COLOR"] == "never", (
        "diagnostics must omit terminal colour codes"
    )
    assert result["SENTINEL"] == "kept", (
        "unrelated injected settings must remain available"
    )
    assert injected == original, "environment preparation must not mutate its input"


def test_consumer_environment_forwards_the_postgres_url(tmp_path: Path) -> None:
    """The PostgreSQL service URL reaches the consumer environment unchanged.

    Parameters
    ----------
    tmp_path : Path
        Temporary checkout root used to resolve the toolchain pin.
    """
    url = "postgresql://user:pass@127.0.0.1:5432/db"
    injected = {"PACKAGED_CONSUMER_POSTGRES_URL": url}
    result = cli._consumer_environment(tmp_path, injected)
    assert result["PACKAGED_CONSUMER_POSTGRES_URL"] == url, (
        "the test database URL must be forwarded to each consumer"
    )
    assert injected == {"PACKAGED_CONSUMER_POSTGRES_URL": url}, (
        "environment preparation must not mutate its input"
    )


def test_postgres_case_without_url_fails_before_cargo(
    fake_consumer: ConsumerContext,
) -> None:
    """A PostgreSQL fixture cannot resolve or run without the service URL.

    Parameters
    ----------
    fake_consumer : ConsumerContext
        Recording Cargo context whose environment omits the database URL.
    """
    calls = Path(fake_consumer.env["CALLS"])
    calls.touch()
    with pytest.raises(QualificationError, match="PACKAGED_CONSUMER_POSTGRES_URL"):
        qualify_case(fake_consumer, CASES[2], calls.parent / "work")
    assert calls.read_text() == "", "missing URL must fail before any Cargo command"


@pytest.fixture
def consumer_context(tmp_path: Path) -> ConsumerContext:
    """Create a real fixture template and small candidate archive for orchestration."""
    root = tmp_path / "checkout"
    fixture = root / "tests" / "packaged_consumer" / CASES[0].name
    actual = Path(__file__).resolve().parents[1] / "packaged_consumer" / CASES[0].name
    shutil.copytree(actual, fixture)
    archive = tmp_path / "candidate.crate"
    with tarfile.open(archive, "w:gz") as tar:
        content = b'[package]\nname="diesel-cte-ext"\nversion="0.4.0"\n'
        entry = tarfile.TarInfo("diesel-cte-ext-0.4.0/Cargo.toml")
        entry.size = len(content)
        tar.addfile(entry, io.BytesIO(content))
    return ConsumerContext(
        root,
        archive,
        "0.4.0",
        "diesel-cte-ext",
        tmp_path / "target",
        tmp_path / "diagnostics",
        [sys.executable],
        {"CARGO_HOME": str(tmp_path / "cargo-home")},
    )


def test_materialize_consumer_rejects_existing_lockfile(
    consumer_context: ConsumerContext, tmp_path: Path
) -> None:
    """An inherited fixture lockfile must prevent fresh-resolution qualification."""
    fixture = consumer_context.repo_root / "tests" / "packaged_consumer" / CASES[0].name
    (fixture / "Cargo.lock").write_text("version=4\n")
    with pytest.raises(QualificationError, match="fixture must not carry a lockfile"):
        materialize_consumer(consumer_context, CASES[0], tmp_path / "work")
    assert not (tmp_path / "work").exists(), "locked fixtures must fail before extraction"
    assert not consumer_context.diagnostics.exists(), "no manifest should be recorded"


@pytest.fixture
def fake_consumer(consumer_context: ConsumerContext, tmp_path: Path) -> ConsumerContext:
    """Record each Cargo invocation and emit a configurable lockfile source."""
    fake = tmp_path / "cargo.py"
    fake.write_text(r'''import os, pathlib, sys
with open(os.environ["CALLS"], "a") as log:
    print(*sys.argv[1:], file=log)
selected = sys.argv[1] == "+1.88.0"
if selected:
    sys.argv.pop(1)
if sys.argv[1] == "generate-lockfile":
    source = os.environ.get("SOURCE", "registry+https://github.com/rust-lang/crates.io-index")
    pathlib.Path("Cargo.lock").write_text(f'[[package]]\nname="diesel"\nversion="2.4.1"\nsource="{source}"\n')
elif sys.argv[1] == "tree":
    print("diesel-cte-ext v0.4.0|sqlite\ndiesel v2.4.1|sqlite\nlibsqlite3-sys v0.40.0|pkg-config")
elif sys.argv[1] == "test":
    print("test", os.environ.get("TEST_NAME", "unrelated_test"), "... ok")
elif sys.argv[1] == "rustc":
    assert sys.argv[2:] == ["--locked", "--lib", "--", "--version"], sys.argv
    print("rustc 1.88.0" if selected else os.environ.get("RUSTC", "rustc 1.99.1"))
''')
    return replace(
        consumer_context,
        command=[sys.executable, str(fake)],
        env={**consumer_context.env, "CALLS": str(tmp_path / "calls")},
    )


def test_qualify_case_requires_expected_successful_test(fake_consumer: ConsumerContext) -> None:
    """A successful process that ran no matching test cannot qualify the package."""
    outcomes = list(cli.qualify_consumers(fake_consumer))
    assert len(outcomes) == 1, "stop after the first rejected case"
    result = outcomes[0]
    assert isinstance(result.error, QualificationError), result
    assert "expected tests::recursive_sequence_returns_rows to pass" in str(result.error), result
    assert cli._case_line(result).startswith(f"{CASES[0].name}: FAIL"), result
    log = fake_consumer.diagnostics / CASES[0].name / "test.log"
    assert "test unrelated_test ... ok" in log.read_text(), (
        "the failure must follow a successful test process"
    )


@pytest.mark.parametrize(
    "stage,reason,commands",
    [
        ("config", "overrides", []),
        ("lock", "unexpected Cargo sources", ["generate-lockfile"]),
    ],
)
def test_qualify_case_stops_on_substitution(
    fake_consumer: ConsumerContext, stage: str, reason: str, commands: list[str]
) -> None:
    """Reject overrides before resolution and unexpected sources before tree or test."""
    calls = Path(fake_consumer.env["CALLS"])
    calls.touch()
    if stage == "config":
        home = Path(fake_consumer.env["CARGO_HOME"])
        home.mkdir()
        (home / "config.toml").write_text('[patch.crates-io]\ndiesel={path="alternate"}')
    else:
        fake_consumer.env["SOURCE"] = "git+https://example.org/diesel"
    with pytest.raises(QualificationError, match=reason):
        qualify_case(fake_consumer, CASES[0], calls.parent / "work")
    assert calls.read_text().splitlines() == commands, "Cargo ran beyond the failed check"
    if stage == "lock":
        report = fake_consumer.diagnostics / CASES[0].name / "sources.txt"
        assert report.read_text() == "diesel 2.4.1 unexpected\n", report


def test_candidate_probes_use_checkout(consumer_context: ConsumerContext) -> None:
    """Build the provenance lines from injected commands in the requested checkout."""
    (consumer_context.repo_root / "probe-marker").touch()
    probe = [sys.executable, "-c", """import pathlib, sys
assert pathlib.Path("probe-marker").is_file(), "probe must run at checkout root"
if sys.argv[2] == "rev-parse":
    print("abc123")
elif sys.argv[2] == "--version":
    print(sys.argv[1], "1.88")
"""]
    context = replace(consumer_context, command=[*probe, "cargo"])
    lines = cli._candidate_details(context, "digest", [*probe, "git"])
    assert lines[-2:] == [
        "source-tree: abc123 (clean)", "cargo: cargo 1.88"
    ], lines
    with pytest.raises(QualificationError, match="probe failed: exit 9"):
        cli._candidate_details(context, "digest", [sys.executable, "-c", "raise SystemExit(9)"])


@pytest.mark.parametrize(
    "launcher,override,expected",
    [
        ([], {}, "rustc 1.99.1"),
        ([], {"RUSTC": "rustc 1.90.0"}, "rustc 1.90.0"),
        (["+1.88.0"], {"RUSTUP_TOOLCHAIN": "stable"}, "rustc 1.88.0"),
    ],
)
def test_consumer_reports_cargo_compiler(
    fake_consumer: ConsumerContext, launcher: list[str], override: dict[str, str], expected: str
) -> None:
    """The consumer launcher selects the compiler even when the default differs."""
    case = CASES[0]
    context = replace(
        fake_consumer,
        command=[*fake_consumer.command, *launcher],
        env={**fake_consumer.env, **override, "TEST_NAME": case.expected_test},
    )
    versions = qualify_case(context, case, context.repo_root.parent / "work")
    assert versions["rustc"] == expected, "compiler must follow the consumer launcher"
    result = cli.CaseResult(case.name, versions)
    report = cli._case_line(result)
    cli._save_summary(context.diagnostics, report)
    assert f"rustc={expected}" in (context.diagnostics / "summary.txt").read_text(), report

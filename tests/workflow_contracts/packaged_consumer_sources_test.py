"""Check source policy in packaged_consumer_sources before accepting a graph.

Verify overrides raise packaged_consumer_checks.QualificationError and
substituted lockfile entries yield sanitized diagnostics for the runner."""

import sys
from pathlib import Path

import pytest

# E402 keeps the uninstalled gate modules importable outside the checkout root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from packaged_consumer_checks import QualificationError  # noqa: E402
from packaged_consumer_sources import check_configuration, classify_sources  # noqa: E402


@pytest.mark.parametrize(
    "location", ["home/config.toml", ".cargo/config", "case/.cargo/config.toml"]
)
def test_patch_rejected_before_resolution(tmp_path: Path, location: str) -> None:
    """A same-version patch cannot hide in any effective configuration."""
    config = tmp_path / location
    config.parent.mkdir(parents=True)
    env = {"CARGO_HOME": str(tmp_path / "home")}
    config.write_text("[build]\njobs=1\n")
    check_configuration(tmp_path / "case", env, ["cargo"])
    config.write_text('[patch.crates-io]\ndiesel={path="alternate"}\n')
    with pytest.raises(QualificationError, match="overrides"):
        check_configuration(tmp_path / "case", env, ["cargo"])


@pytest.mark.parametrize("source", ["", 'source="git+https://example.org/diesel"'])
def test_non_registry_dependency_rejected(source: str) -> None:
    """Even a matching version must have the expected registry source."""
    lock = f'[[package]]\nname="diesel"\nversion="2.4.1"\n{source}\n'
    rows, violations = classify_sources(lock, "sqlite-baseline")
    assert violations == ["diesel"], "source substitution must be reported"
    assert rows == ["diesel 2.4.1 unexpected"], "never disclose a replacement URL"


@pytest.mark.parametrize(
    "launcher", [["cargo", "--config", "paths=[]"], ["cargo", "--config=paths=[]"]]
)
def test_configuration_rejects_launcher_overrides(
    tmp_path: Path, launcher: list[str]
) -> None:
    """Both Cargo config argument forms must fail before dependency resolution."""
    with pytest.raises(QualificationError, match="--config overrides"):
        check_configuration(tmp_path, {"CARGO_HOME": str(tmp_path / "home")}, launcher)


@pytest.mark.parametrize(
    "key", ["CARGO_PATCH_CRATES_IO_DIESEL_PATH", "CARGO_SOURCE_CRATES_IO_REPLACE_WITH"]
)
def test_configuration_rejects_environment_overrides(tmp_path: Path, key: str) -> None:
    """Environment source and patch configuration cannot substitute a dependency."""
    env = {"CARGO_HOME": str(tmp_path / "home"), key: "alternate"}
    with pytest.raises(QualificationError, match="override in environment"):
        check_configuration(tmp_path, env, ["cargo"])


@pytest.mark.parametrize(
    "configuration",
    [
        'paths=["alternate"]',
        '[source.crates-io]\nreplace-with="alternate"',
        'include="alternate.toml"',
    ],
)
def test_configuration_rejects_substitution_keys(
    tmp_path: Path, configuration: str
) -> None:
    """Source replacement, path overrides and includes are rejected as Cargo inputs."""
    config = tmp_path / "home" / "config.toml"
    config.parent.mkdir()
    config.write_text(configuration)
    with pytest.raises(QualificationError, match="overrides or includes"):
        check_configuration(
            tmp_path / "consumer", {"CARGO_HOME": str(config.parent)}, ["cargo"]
        )


def test_configuration_checks_child_home(tmp_path: Path) -> None:
    """The child home controls Cargo configuration without CARGO_HOME."""
    home = tmp_path / "child"
    config = home / ".cargo" / "config.toml"
    config.parent.mkdir(parents=True)
    env = {"HOME": str(home)}
    consumer = tmp_path / "consumer"
    check_configuration(consumer, env, ["cargo"])
    config.write_text('paths=["alternate"]')
    with pytest.raises(QualificationError, match="overrides"):
        check_configuration(consumer, env, ["cargo"])


@pytest.mark.parametrize("env", [{}, {"HOME": ""}, {"HOME": "relative"}])
def test_configuration_requires_known_cargo_home(tmp_path: Path, env: dict[str, str]) -> None:
    """An ambiguous home cannot silently fall back to the parent's settings."""
    with pytest.raises(QualificationError, match="absolute HOME"):
        check_configuration(tmp_path, env, ["cargo"])

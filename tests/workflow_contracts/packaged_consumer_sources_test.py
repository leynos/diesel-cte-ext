"""Reject dependency substitution before qualifying a packaged consumer."""

import sys
from pathlib import Path

import pytest

# E402 keeps the uninstalled gate modules importable outside the checkout root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from packaged_consumer_checks import QualificationError  # noqa: E402
from packaged_consumer_sources import check_configuration, record_sources  # noqa: E402


@pytest.mark.parametrize("location", ["home/config.toml", ".cargo/config", "case/.cargo/config.toml"])
def test_patch_rejected_before_resolution(tmp_path: Path, location: str) -> None:
    """A same-version patch cannot hide in any effective configuration."""
    config = tmp_path / location
    config.parent.mkdir(parents=True)
    env = {"CARGO_HOME": str(tmp_path / "home")}
    config.write_text('[build]\njobs=1\n')
    check_configuration(tmp_path / "case", env, ["cargo"])
    config.write_text('[patch.crates-io]\ndiesel={path="alternate"}\n')
    with pytest.raises(QualificationError, match="overrides"):
        check_configuration(tmp_path / "case", env, ["cargo"])


@pytest.mark.parametrize("source", ["", 'source="git+https://example.org/diesel"'])
def test_non_registry_dependency_rejected(tmp_path: Path, source: str) -> None:
    """Even a matching version must have the expected registry source."""
    lock = tmp_path / "Cargo.lock"
    lock.write_text(f'[[package]]\nname="diesel"\nversion="2.4.1"\n{source}\n')
    report = tmp_path / "sources.txt"
    with pytest.raises(QualificationError, match="unexpected Cargo sources for .*diesel"):
        record_sources(lock, "sqlite-baseline", report)
    assert "unexpected" in report.read_text(), "source report must identify substitution"

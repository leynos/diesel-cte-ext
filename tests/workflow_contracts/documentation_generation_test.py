"""Exercise pure documentation rendering and the generation filesystem boundary.

These contracts complement documentation_contracts_test by checking the workspace
builders, exact lockfile copies and failure propagation without invoking Cargo.
The CLI checks call test_documentation_contracts.main with a controlled Make
adapter, so its reporting and generation actions remain independently visible.
"""

import sys
import tomllib
from pathlib import Path
from unittest.mock import Mock, call

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import test_documentation_contracts as entrypoint
from documentation_contracts import generation, registry, rust
from documentation_contracts.loader import load
from documentation_test_files import copy_documented_tree

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def maintained_tree(tmp_path: Path) -> Path:
    """Supply the shared maintained repository fixture for generation tests.

    Parameters
    ----------
    tmp_path : Path
        Pytest-owned temporary parent directory.

    Returns
    -------
    Path
        Copied Markdown, Cargo metadata and examples in an unusual path.
    """
    return copy_documented_tree(tmp_path, ROOT)


@pytest.mark.parametrize("version", ["0.4.0", "0.4.0-beta1", "12.30.40-rc.2"])
def test_workspace_renderer_is_pure_and_preserves_identity(
    monkeypatch: pytest.MonkeyPatch,
    version: str,
) -> None:
    """The renderer must express candidate metadata without filesystem access.

    Parameters
    ----------
    monkeypatch : pytest.MonkeyPatch
        Patch manager restoring the forbidden filesystem operations.
    version : str
        Candidate version rendered as an exact dependency requirement.
    """
    forbidden = Mock(
        side_effect=AssertionError("pure rendering must not access the filesystem")
    )
    for name in (
        "resolve",
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "mkdir",
    ):
        monkeypatch.setattr(Path, name, forbidden)
    root = Path('/candidate/team\'s "café" 🦀\x7f')
    manifest = tomllib.loads(
        generation.render_workspace_manifest(root, version, "0.9.0")
    )
    dependency = manifest["dependencies"]["diesel-cte-ext"]
    assert dependency["path"] == str(root), (
        "TOML encoding must preserve the repository path"
    )
    assert dependency["version"] == "=" + version, (
        "execution must select the exact candidate version"
    )
    assert dependency["features"] == ["async"], (
        "execution must exercise asynchronous support"
    )
    assert manifest["dependencies"]["pgtestkit"]["version"] == "0.9.0", (
        "worker requirement must come from the supplied root metadata"
    )
    assert manifest["workspace"]["resolver"] == "2", "execution must retain resolver 2"
    assert manifest["profile"]["dev"] == {"debug": 0, "incremental": False}, (
        "generated builds must retain the repository build profile"
    )
    forbidden.assert_not_called()


@pytest.mark.parametrize("identifier", sorted(registry.MANIFESTS))
def test_consumer_renderer_uses_maintained_dependency_body(identifier: str) -> None:
    """Every generated consumer must retain its maintained dependency declaration.

    Parameters
    ----------
    identifier : str
        Registered maintained manifest example selected for rendering.
    """
    example = load(ROOT)[identifier]
    root = Path('/candidate/"quoted" 🦀')
    rendered = generation.render_consumer_manifest(root, identifier, example.body)
    manifest = tomllib.loads(rendered)
    original = tomllib.loads(example.body)
    assert manifest["dependencies"] == original["dependencies"], (
        "consumer dependency semantics must match the maintained example"
    )
    assert example.body in rendered, (
        "rendering must retain the exact maintained fence body"
    )
    assert manifest["patch"]["crates-io"]["diesel-cte-ext"]["path"] == str(root), (
        "consumer patch must resolve the supplied repository"
    )
    assert manifest["package"]["name"] == identifier, (
        "consumer identity must identify its maintained example"
    )


def test_preparation_writes_the_current_rust_bodies(maintained_tree: Path) -> None:
    """Generation must write the public API contracts loaded from current Markdown.

    Parameters
    ----------
    maintained_tree : Path
        Temporary maintained repository fixture.
    """
    examples = load(maintained_tree)
    generation.prepare(maintained_tree, examples)
    output = maintained_tree / "target/documentation-contracts"
    source = (output / "src/lib.rs").read_text(encoding="utf-8")
    assert source.startswith(rust.PREAMBLE), (
        "library source must establish the controlled database fixtures"
    )
    for identifier in registry.RUST:
        assert examples[identifier].body in source, (
            f"generated library must contain maintained Rust body {identifier}"
        )
    for identifier in registry.MANIFESTS:
        consumer = output / "consumers" / identifier
        assert (
            (consumer / "src/main.rs")
            .read_text(encoding="utf-8")
            .endswith("fn main() {}\n")
        ), f"consumer {identifier} must have a compilable entrypoint"


def test_missing_lockfile_refuses_preparation_before_outputs(
    maintained_tree: Path,
) -> None:
    """Missing preparation inputs must fail before creating output workspaces.

    Parameters
    ----------
    maintained_tree : Path
        Temporary maintained repository fixture whose lockfile is removed.
    """
    (maintained_tree / "Cargo.lock").unlink()
    with pytest.raises(FileNotFoundError):
        generation.prepare(maintained_tree, load(maintained_tree))
    assert not (maintained_tree / "target").exists(), (
        "missing lockfile must prevent generation writes"
    )


@pytest.mark.parametrize("blocked", ["consumers", "src"])
def test_generation_propagates_real_write_failures(
    maintained_tree: Path, blocked: str
) -> None:
    """Filesystem failures must escape orchestration without replacing existing files.

    Parameters
    ----------
    maintained_tree : Path
        Temporary maintained repository fixture.
    blocked : str
        Output directory blocked by an existing regular file.
    """
    output = maintained_tree / "target/documentation-contracts"
    output.mkdir(parents=True)
    obstruction = output / blocked
    obstruction.write_bytes(b"existing fixture")
    with pytest.raises(OSError):
        generation.prepare(maintained_tree, load(maintained_tree))
    assert obstruction.read_bytes() == b"existing fixture", (
        "generation must preserve the obstructing file"
    )
    assert not (output / "src/lib.rs").exists(), (
        "a refused write must not produce a completed library"
    )


@pytest.mark.parametrize("check", [True, False])
def test_check_action_reports_count_without_generation(
    maintained_tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    check: bool,
) -> None:
    """Only the check flag must report validated counts while leaving outputs absent.

    Parameters
    ----------
    maintained_tree : Path
        Temporary maintained repository fixture.
    monkeypatch : pytest.MonkeyPatch
        Patch manager supplying CLI arguments and the controlled Make adapter.
    capsys : pytest.CaptureFixture[str]
        Capture of the public CLI report.
    check : bool
        Whether the distinct reporting action is selected.
    """
    arguments = ["documentation-contracts", "--root", str(maintained_tree)]
    if check:
        arguments.append("--check")
    monkeypatch.setattr(sys, "argv", arguments)
    resolver = Mock()
    monkeypatch.setattr(entrypoint, "run_make_target", resolver)
    entrypoint.main()
    expected = "Validated 21 documentation examples.\n" if check else ""
    assert capsys.readouterr().out == expected, (
        "only --check must emit the validated example count"
    )
    assert not (maintained_tree / "target").exists(), (
        "checking must not generate Cargo workspaces"
    )
    assert resolver.call_args_list == [
        call(maintained_tree, target) for target in ("check-fmt", "lint", "test")
    ], "checking must resolve each documented target through the CLI adapter"


def test_failed_check_emits_no_success_report(
    maintained_tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invalid maintained inputs must fail before the check action reports success.

    Parameters
    ----------
    maintained_tree : Path
        Temporary repository fixture whose package MSRV is deliberately corrupted.
    monkeypatch : pytest.MonkeyPatch
        Patch manager supplying CLI arguments and its controlled Make adapter.
    capsys : pytest.CaptureFixture[str]
        Capture of the public CLI report.
    """
    manifest = maintained_tree / "Cargo.toml"
    original = manifest.read_text(encoding="utf-8")
    assert 'rust-version = "1.88"' in original, (
        "negative control must change the declared package MSRV"
    )
    manifest.write_text(
        original.replace('rust-version = "1.88"', 'rust-version = "1.87"'),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["documentation-contracts", "--root", str(maintained_tree), "--check"],
    )
    resolver = Mock()
    monkeypatch.setattr(entrypoint, "run_make_target", resolver)
    with pytest.raises(ValueError, match="package-wide Rust 1.88 contract changed"):
        entrypoint.main()
    assert capsys.readouterr().out == "", (
        "a refused check must not print a successful count"
    )
    assert not (maintained_tree / "target").exists(), (
        "a refused check must not create build workspaces"
    )
    resolver.assert_not_called()

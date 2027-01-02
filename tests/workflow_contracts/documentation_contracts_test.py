"""Exercise maintained-document corruption and parser failure diagnostics.

The workflow contract suite uses these regression cases to exercise loader and
entrypoint validation against copied maintained documents. Deliberate source
corruptions, injected Make resolvers and generation failures check the public
documentation gate boundary. documentation_contracts_properties_test adds an
independent grammar model, while documentation_generation_test covers rendering
and CLI actions without launching Cargo.
"""

import subprocess
import sys
import tomllib
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from documentation_contracts.loader import load, parse
from documentation_test_files import copy_documented_tree
from test_documentation_contracts import prepare, validate

ROOT = Path(__file__).resolve().parents[2]


MIGRATION = "docs/v0-4-0-migration-guide.md"


@pytest.mark.parametrize(
    ("source", "change", "reason"),
    [
        (
            "Cargo.toml",
            (
                'default = ["sqlite", "postgres"]',
                'default = ["sqlite", "postgres", "async"]',
            ),
            "default must select",
        ),
        ("Cargo.toml", ('"dep:diesel-async",', ""), "async must activate"),
        ("Cargo.toml", (', "diesel-async?/postgres"', ""), "postgres must select only"),
        (
            "Cargo.toml",
            ('"diesel-async?/sqlite"', '"diesel-async/sqlite"'),
            "sqlite must select only",
        ),
        (
            MIGRATION,
            ('version = "0.3" }', 'version = "0.2" }'),
            "migration contract changed",
        ),
        (
            MIGRATION,
            (
                'version = "0.3", features = ["postgres"]',
                'version = "0.3", features = ["sqlite"]',
            ),
            "migration contract changed",
        ),
    ],
)
def test_feature_and_migration_contracts(
    documented_tree: Path, source: str, change: tuple[str, str], reason: str
) -> None:
    """Reject changed package edges and inaccurate historical declarations.

    Parameters
    ----------
    documented_tree : Path
        Disposable copy of the shipped inputs.
    source : str
        Manifest or migration guide to corrupt.
    change : tuple[str, str]
        Original declaration and its deliberate corruption.
    reason : str
        Expected diagnostic for the changed activation edge.
    """
    validate(documented_tree, lambda target: None)
    before, after = change
    manifest = documented_tree / source
    original = manifest.read_text(encoding="utf-8")
    assert original.count(before) == 1, "mutation must target one declaration"
    manifest.write_text(original.replace(before, after), encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        validate(documented_tree, lambda target: None)


@pytest.mark.parametrize(
    "body,reason",
    [
        ("```rust\nlet a = 1;\n```", "missing"),
        ("<!-- tested-example: Bad -->\n```rust\n```", "malformed"),
        ("<!-- tested-example: good -->\n```rust\n", "unterminated"),
        ("<!-- tested-example: good -->\n~~~rust\n~~~", "unsupported"),
        ("<!-- tested-example: good -->\n ```rust\n ```", "unsupported"),
        ("<!-- tested-example: good -->\ntext\n```rust\n```", "immediately"),
        ("<!-- tested-example: good -->", "orphaned"),
    ],
)
def test_parser_rejects_bad_structure(body: str, reason: str) -> None:
    """Malformed structures cannot silently escape the example inventory.

    Parameters
    ----------
    body : str
        Malformed Markdown supplied by the parametrized regression case.
    reason : str
        Expected diagnostic fragment identifying the malformed structure.
    """
    with pytest.raises(ValueError, match=rf"guide.md:[0-9]+:.*{reason}"):
        parse(body, "guide.md")


@pytest.fixture
def documented_tree(tmp_path: Path) -> Path:
    """Copy shipped documents so negative controls exercise the actual gate.

    Parameters
    ----------
    tmp_path : Path
        Pytest-owned temporary directory isolated to this test invocation.

    Returns
    -------
    Path
        Copied repository tree containing documents, Cargo metadata and examples.
    """
    return copy_documented_tree(tmp_path, ROOT)


@pytest.mark.parametrize(
    "old,new,reason",
    [
        (
            "tested-example: readme-series",
            "tested-example: unknown-example",
            "unknown or untested",
        ),
        ("tested-example: readme-series", "tested-example: readme-graph", "duplicate"),
        ("<!-- tested-example: readme-series -->\n", "", "missing"),
        ("Rust 1.88", "Rust 1.87", "MSRV guarantee"),
        ("default-features = false", "default-features = ", "malformed TOML"),
        (
            'features = ["postgres"]',
            'features = ["sqlite"]',
            "declare Diesel 2.4 PostgreSQL",
        ),
        ("dependency-version", 'version = "0.3"', "dependency version"),
        (
            "cargo run --example sqlite_fibonacci",
            "cargo run --example nonexistent",
            "command differs",
        ),
        (
            "cargo run --example sqlite_fibonacci",
            "cargo run --example '",
            "malformed documented command",
        ),
    ],
)
def test_corrupt_shipped_readme_fails(
    documented_tree: Path, old: str, new: str, reason: str
) -> None:
    """A shipped document passes first, then its corruption fails the same gate.

    Parameters
    ----------
    documented_tree : Path
        Temporary repository tree copied from the maintained sources.
    old : str
        Existing maintained text selected for corruption.
    new : str
        Replacement text that violates a documented contract.
    reason : str
        Expected diagnostic fragment identifying the deliberate corruption.
    """
    validate(documented_tree, lambda target: None)
    if old == "dependency-version":
        dependency = tomllib.loads(load(documented_tree)["readme-dependency"].body)[
            "dependencies"
        ]["diesel-cte-ext"]
        old = f'version = "{dependency["version"]}"'
    document = documented_tree / "README.md"
    original = document.read_text()
    assert old in original, "negative control must mutate an existing shipped example"
    # The MSRV guarantee may be stated more than once in a maintained guide;
    # corrupting every statement is the negative control for that contract.
    if old == "Rust 1.88":
        document.write_text(original.replace(old, new))
    else:
        document.write_text(original.replace(old, new, 1))
    with pytest.raises(ValueError, match=reason):
        validate(documented_tree, lambda target: None)


def test_shipped_inventory_has_semantic_dispositions() -> None:
    """Every maintained fence has a valid, explicit execution or historical role."""
    assert len(validate(ROOT, lambda target: None)) == 21, (
        "all 21 maintained examples must be tested"
    )


def test_validation_uses_only_the_injected_make_resolver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The validation boundary must never start a process on its own.

    Parameters
    ----------
    monkeypatch : pytest.MonkeyPatch
        Pytest patch manager that restores temporary process or cwd changes.
    """
    process = Mock(
        side_effect=AssertionError("validation must use the injected resolver")
    )
    monkeypatch.setattr(subprocess, "run", process)
    targets: list[str] = []
    validate(ROOT, targets.append)
    assert targets == ["check-fmt", "lint", "test"], (
        "each documented Make target must be resolved through the explicit dependency"
    )
    process.assert_not_called()


@pytest.mark.parametrize(
    "error", [OSError("make unavailable"), subprocess.CalledProcessError(2, "make")]
)
def test_make_resolver_failures_preserve_source_diagnostics(error: Exception) -> None:
    """Launch and exit failures must identify the owning maintained example.

    Parameters
    ----------
    error : Exception
        Process launch or exit error raised by the injected resolver.
    """
    resolver = Mock(side_effect=error)
    with pytest.raises(
        ValueError,
        match=r"README\.md:[0-9]+: readme-gates: documented Make target check-fmt is unavailable",
    ) as refusal:
        validate(ROOT, resolver)
    assert refusal.value.__cause__ is error, (
        "resolution refusal must preserve its underlying failure"
    )


@pytest.mark.parametrize("relative", [True, False])
def test_preparation_dependency_paths_resolve_to_the_repository(
    documented_tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative: bool,
) -> None:
    """Both generated manifest forms must resolve the root selected by the caller.

    Parameters
    ----------
    documented_tree : Path
        Temporary repository tree copied from the maintained sources.
    monkeypatch : pytest.MonkeyPatch
        Pytest patch manager that restores temporary process or cwd changes.
    relative : bool
        Whether preparation receives a relative root instead of an absolute path.
    """
    monkeypatch.chdir(documented_tree)
    root = Path(".") if relative else documented_tree
    lock = (
        (root / "Cargo.lock")
        .read_bytes()
        .replace(b"\r\n", b"\n")
        .replace(b"\n", b"\r\n")
    )
    assert b"\r\n" in lock, "fixture must expose newline conversion"
    (root / "Cargo.lock").write_bytes(lock)
    prepare(root, load(root))
    output = documented_tree / "target/documentation-contracts"
    execution = tomllib.loads((output / "Cargo.toml").read_text(encoding="utf-8"))
    manifests = list((output / "consumers").glob("*/Cargo.toml"))
    assert len(manifests) == 6, (
        "all documented dependency declarations must receive a consumer manifest"
    )
    dependencies = [
        execution["dependencies"]["diesel-cte-ext"],
        *(
            tomllib.loads(manifest.read_text(encoding="utf-8"))["patch"]["crates-io"][
                "diesel-cte-ext"
            ]
            for manifest in manifests
        ),
    ]
    for manifest, dependency in zip(
        [output / "Cargo.toml", *manifests], dependencies, strict=True
    ):
        assert (manifest.parent / "Cargo.lock").read_bytes() == lock, (
            f"{manifest} must receive an exact copy of the original lockfile"
        )
        path = Path(dependency["path"])
        assert path.is_absolute(), (
            "generated dependencies must retain the resolved absolute repository path"
        )
        assert (manifest.parent / path).resolve() == documented_tree.resolve(), (
            "Cargo must resolve each generated manifest dependency to the selected repository"
        )


def test_missing_documented_example(documented_tree: Path) -> None:
    """Reject missing executable targets even when commands match the registry.

    Parameters
    ----------
    documented_tree : Path
        Copy of the shipped documents and examples.
    """
    validate(documented_tree, lambda target: None)
    (documented_tree / "examples/sqlite_fibonacci.rs").unlink()
    with pytest.raises(ValueError, match="documented example target does not exist"):
        validate(documented_tree, lambda target: None)


def test_reject_unavailable_historical_feature(documented_tree: Path) -> None:
    """Reject the dependency name as a v0.3.0 feature.

    Parameters
    ----------
    documented_tree : Path
        Copy of the shipped documents and package metadata.
    """
    validate(documented_tree, lambda target: None)
    guide = documented_tree / "docs/v0-4-0-migration-guide.md"
    original = guide.read_text(encoding="utf-8")
    before = 'version = "0.3", features = ["async"]'
    assert original.count(before) == 1, "the historical async example must be unique"
    guide.write_text(
        original.replace(before, 'version = "0.3", features = ["diesel-async"]'),
        encoding="utf-8",
    )
    with pytest.raises(
        ValueError, match=r"migration-guide\.md:[0-9]+:.*dependency version"
    ):
        validate(documented_tree, lambda target: None)

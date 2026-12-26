"""Exercise maintained-document corruption and parser failure diagnostics."""

import shutil
import sys
import tomllib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from documentation_contracts.loader import DOCUMENTS, load, parse
from test_documentation_contracts import validate

ROOT = Path(__file__).resolve().parents[2]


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
    """Malformed structures cannot silently escape the example inventory."""
    with pytest.raises(ValueError, match=rf"guide.md:[0-9]+:.*{reason}"):
        parse(body, "guide.md")


@pytest.fixture
def documented_tree(tmp_path: Path) -> Path:
    """Copy shipped documents so negative controls exercise the actual gate."""
    for name in (*DOCUMENTS, "Cargo.toml", "Makefile"):
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, destination)
    shutil.copytree(ROOT / "examples", tmp_path / "examples")
    # The command registry resolves real targets through make's dry run.
    for name in ("scripts", ".cargo"):
        shutil.copytree(ROOT / name, tmp_path / name)
    return tmp_path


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
    """A shipped document passes first, then its corruption fails the same gate."""
    validate(documented_tree)
    if old == "dependency-version":
        dependency = tomllib.loads(load(documented_tree)["readme-dependency"].body)[
            "dependencies"
        ]["diesel-cte-ext"]
        old = f'version = "{dependency["version"]}"'
    document = documented_tree / "README.md"
    original = document.read_text()
    assert old in original, "negative control must mutate an existing shipped example"
    document.write_text(original.replace(old, new, 1))
    with pytest.raises(ValueError, match=reason):
        validate(documented_tree)


def test_shipped_inventory_has_semantic_dispositions() -> None:
    """Every maintained fence has a valid, explicit execution or historical role."""
    assert len(validate(ROOT)) == 21, "all 21 maintained examples must be tested"

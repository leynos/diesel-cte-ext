"""Validate documentation contracts and generate the warmed execution crate.

Run ``python3 scripts/test_documentation_contracts.py --prepare`` before Cargo
warm-up, then ``--check`` before the offline measured test execution.
"""

import argparse
import shlex
import subprocess
import tomllib
from pathlib import Path

from documentation_contracts import registry, rust
from documentation_contracts.loader import load


def validate(root: Path) -> dict:
    """Require every fence to have a known, tested semantic disposition."""
    examples = load(root)
    expected = (
        set(registry.HISTORICAL)
        | set(registry.MANIFESTS)
        | set(registry.COMMANDS)
        | registry.RUST
    )
    if set(examples) != expected:
        unknown = set(examples) - expected
        if unknown:
            raise examples[min(unknown)].fail("unknown or untested example identifier")
        raise ValueError(
            f"documentation registry mismatch: missing={expected - set(examples)}"
        )
    package = tomllib.loads((root / "Cargo.toml").read_text())
    if package["package"]["rust-version"] != "1.88":
        raise ValueError("Cargo.toml: package-wide Rust 1.88 contract changed")
    features = package["features"]
    for backend in ("postgres", "sqlite"):
        if set(features[backend]) != {f"diesel/{backend}", f"diesel-async?/{backend}"}:
            raise ValueError(
                f"Cargo.toml: {backend} must select only its backend and weak async edge"
            )
    if (
        set(features["default"]) != {"sqlite", "postgres"}
        or "dep:diesel-async" not in features["async"]
    ):
        raise ValueError("Cargo.toml: default or async activation contract changed")
    for name in ("README.md", "docs/users-guide.md", "docs/v0-4-0-migration-guide.md"):
        text = (root / name).read_text()
        if "Rust 1.88" not in text:
            raise ValueError(f"{name}: Rust 1.88 MSRV guarantee is missing")
    for identifier, example in examples.items():
        if identifier in registry.RUST:
            if example.language not in ("rust", "rust,no_run"):
                raise example.fail("expected a compiled Rust example")
        elif identifier in registry.COMMANDS:
            validate_commands(root, example)
        else:
            validate_manifest(package, example)
    return examples


def validate_commands(root: Path, example) -> None:
    """Parse commands into an allowlisted invocation and inspect owning fixtures."""
    if example.language != "bash":
        raise example.fail("expected bash command list")
    try:
        commands = [
            shlex.split(line) for line in example.body.splitlines() if line.strip()
        ]
    except ValueError as error:
        raise example.fail(f"malformed documented command: {error}") from error
    if commands != registry.COMMANDS[example.identifier]:
        raise example.fail("command differs from its controlled execution disposition")
    for command in commands:
        if command[0] == "cargo":
            if not (root / "examples" / (command[-1] + ".rs")).is_file():
                raise example.fail("documented example target does not exist")
        else:
            # make parses the actual target without executing arbitrary Markdown.
            try:
                subprocess.run(
                    ["make", "--dry-run", command[-1]],
                    cwd=root,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
            except subprocess.CalledProcessError as error:
                raise example.fail(
                    f"documented Make target {command[-1]} is unavailable"
                ) from error


def validate_manifest(package: dict, example) -> None:
    """Compare parsed dependency declarations with their historical or live role."""
    if example.language != "toml":
        raise example.fail("expected TOML dependency declaration")
    try:
        manifest = tomllib.loads(example.body)
    except tomllib.TOMLDecodeError as error:
        raise example.fail(f"malformed TOML: {error}") from error
    dependencies = manifest.get("dependencies")
    if not isinstance(dependencies, dict):
        raise example.fail("dependency declarations must form a TOML table")
    if example.identifier == "readme-dependency":
        diesel = dependencies.get("diesel", {})
        if diesel != {
            "version": "2.4",
            "default-features": False,
            "features": ["postgres"],
        }:
            raise example.fail("quickstart must declare Diesel 2.4 PostgreSQL directly")
    try:
        dependency = manifest["dependencies"]["diesel-cte-ext"]
        actual_features = dependency.get("features", [])
        if example.identifier in registry.HISTORICAL:
            valid = dependency["version"] == "0.3" and set(actual_features) == set(
                registry.HISTORICAL[example.identifier]
            )
        else:
            features, defaults = registry.MANIFESTS[example.identifier]
            version = package["package"]["version"]
            allowed = (
                {"=" + version} if "-" in version else {"0.4", version, "=" + version}
            )
            valid = (
                dependency["version"] in allowed
                and set(actual_features) == set(features)
                and dependency.get("default-features", True) == defaults
            )
            valid = valid and all(
                feature in package["features"] for feature in features
            )
        if not valid:
            raise example.fail(
                "dependency version, backend, defaults or async migration contract changed"
            )
    except (KeyError, AttributeError, TypeError) as error:
        raise example.fail("missing or malformed dependency declaration") from error


def prepare(root: Path, examples: dict) -> None:
    """Generate Cargo inputs from document bodies, never copied source fixtures."""
    output = root / "target/documentation-contracts"
    (output / "src").mkdir(parents=True, exist_ok=True)
    root_package = tomllib.loads((root / "Cargo.toml").read_text())
    pgtestkit = root_package["dev-dependencies"]["pgtestkit"]["version"]
    candidate_version = root_package["package"]["version"]
    manifest = f'''[package]
name = "documentation-contracts"
version = "0.0.0"
edition = "2024"
publish = false
[workspace]
resolver = "2"
[dependencies]
diesel-cte-ext = {{ path = {str(root)!r}, version = "={candidate_version}", features = ["async"] }}
diesel = {{ version = "2.4", features = ["sqlite", "postgres"] }}
diesel-async = {{ version = "0.10", features = ["postgres", "tokio"] }}
tokio = {{ version = "1", features = ["rt-multi-thread"] }}
pgtestkit = {{ version = "{pgtestkit}", features = ["diesel-support"] }}
[profile.dev]
debug = 0
incremental = false
'''
    (output / "Cargo.toml").write_text(manifest)
    lock = output / "Cargo.lock"
    lock.write_text((root / "Cargo.lock").read_text())
    for identifier in registry.MANIFESTS:
        consumer = output / "consumers" / identifier
        (consumer / "src").mkdir(parents=True, exist_ok=True)
        content = f'[package]\nname = "{identifier}"\nversion = "0.0.0"\nedition = "2024"\nrust-version = "1.88"\n[workspace]\nresolver = "2"\n'
        content += examples[identifier].body
        content += f"\n[patch.crates-io]\ndiesel-cte-ext = {{ path = {str(root)!r} }}\n"
        (consumer / "Cargo.toml").write_text(content)
        (consumer / "Cargo.lock").write_text((root / "Cargo.lock").read_text())
        (consumer / "src/main.rs").write_text(
            "//! Resolve the dependency declaration from maintained documentation.\nfn main() {}\n"
        )
    modules = [rust.module(examples[key]) for key in sorted(registry.RUST)]
    (output / "src/lib.rs").write_text(rust.PREAMBLE + "\n".join(modules) + "}\n")


def main() -> None:
    """Validate the repository and optionally prepare compilation inputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--locations", action="store_true")
    args = parser.parse_args()
    examples = validate(args.root)
    if args.prepare:
        prepare(args.root, examples)
    if args.locations:
        for example in examples.values():
            print(f"{example.path}:{example.line}: {example.identifier}")


if __name__ == "__main__":
    main()

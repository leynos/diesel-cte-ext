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


def validate_inventory(examples: dict) -> None:
    """Require every loaded identifier to have an explicit semantic disposition."""
    expected = (
        set(registry.HISTORICAL)
        | set(registry.MANIFESTS)
        | set(registry.COMMANDS)
        | registry.RUST
    )
    unknown = set(examples) - expected
    if unknown:
        raise examples[min(unknown)].fail("unknown or untested example identifier")
    missing = expected - set(examples)
    if missing:
        raise ValueError(f"documentation registry mismatch: missing={missing}")


def validate_backend_features(features: dict, backend: str) -> None:
    """Require the synchronous backend edge and its weak optional async edge."""
    expected = {f"diesel/{backend}", f"diesel-async?/{backend}"}
    if set(features[backend]) != expected:
        raise ValueError(
            f"Cargo.toml: {backend} must select only its backend and weak async edge"
        )


def validate_package(package: dict) -> None:
    """Check the package-wide MSRV and independent backend feature contracts."""
    if package["package"]["rust-version"] != "1.88":
        raise ValueError("Cargo.toml: package-wide Rust 1.88 contract changed")
    features = package["features"]
    for backend in ("postgres", "sqlite"):
        validate_backend_features(features, backend)
    if set(features["default"]) != {"sqlite", "postgres"}:
        raise ValueError("Cargo.toml: default or async activation contract changed")
    if "dep:diesel-async" not in features["async"]:
        raise ValueError("Cargo.toml: default or async activation contract changed")


def validate_msrv_documents(root: Path) -> None:
    """Require the maintained guides to state the checked package MSRV."""
    for name in ("README.md", "docs/users-guide.md", "docs/v0-4-0-migration-guide.md"):
        if "Rust 1.88" not in (root / name).read_text():
            raise ValueError(f"{name}: Rust 1.88 MSRV guarantee is missing")


def require_language(example, allowed: tuple[str, ...], reason: str) -> None:
    """Keep supported fence languages explicit for each semantic disposition."""
    if example.language not in allowed:
        raise example.fail(reason)


def validate_example(root: Path, package: dict, example) -> None:
    """Dispatch one example to its explicitly registered semantic contract."""
    if example.identifier in registry.RUST:
        require_language(
            example, ("rust", "rust,no_run"), "expected a compiled Rust example"
        )
        return
    if example.identifier in registry.COMMANDS:
        validate_commands(root, example)
        return
    validate_manifest(package, example)


def validate(root: Path) -> dict:
    """Require every fence to have a known, tested semantic disposition."""
    examples = load(root)
    validate_inventory(examples)
    package = tomllib.loads((root / "Cargo.toml").read_text())
    validate_package(package)
    validate_msrv_documents(root)
    for example in examples.values():
        validate_example(root, package, example)
    return examples


def parsed_commands(example) -> list[list[str]]:
    """Parse command words without invoking any extracted shell content."""
    require_language(example, ("bash",), "expected bash command list")
    try:
        return [shlex.split(line) for line in example.body.splitlines() if line.strip()]
    except ValueError as error:
        raise example.fail(f"malformed documented command: {error}") from error


def validate_make_command(root: Path, example, target: str) -> None:
    """Ask Make to resolve an allowlisted target without running its recipes."""
    try:
        subprocess.run(
            ["make", "--dry-run", target],
            cwd=root,
            check=True,
            stdout=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError as error:
        raise example.fail(f"documented Make target {target} is unavailable") from error


def validate_command_target(root: Path, example, command: list[str]) -> None:
    """Check the maintained executable or Make target owning an allowed command."""
    if command[0] == "cargo":
        if not (root / "examples" / (command[-1] + ".rs")).is_file():
            raise example.fail("documented example target does not exist")
        return
    validate_make_command(root, example, command[-1])


def validate_commands(root: Path, example) -> None:
    """Parse commands into an allowlisted invocation and inspect owning fixtures."""
    commands = parsed_commands(example)
    if commands != registry.COMMANDS[example.identifier]:
        raise example.fail("command differs from its controlled execution disposition")
    for command in commands:
        validate_command_target(root, example, command)


def parsed_dependencies(example) -> dict:
    """Load a TOML dependency table and retain the documented error location."""
    require_language(example, ("toml",), "expected TOML dependency declaration")
    try:
        manifest = tomllib.loads(example.body)
    except tomllib.TOMLDecodeError as error:
        raise example.fail(f"malformed TOML: {error}") from error
    dependencies = manifest.get("dependencies")
    if not isinstance(dependencies, dict):
        raise example.fail("dependency declarations must form a TOML table")
    return dependencies


def validate_quickstart_dependencies(dependencies: dict, example) -> None:
    """Keep the quickstart's direct Diesel dependency aligned with its examples."""
    if example.identifier != "readme-dependency":
        return
    expected = {"version": "2.4", "default-features": False, "features": ["postgres"]}
    if dependencies.get("diesel", {}) != expected:
        raise example.fail("quickstart must declare Diesel 2.4 PostgreSQL directly")


def live_dependency_matches(package: dict, identifier: str, dependency: dict) -> bool:
    """Check a live declaration against the candidate and selected backend."""
    features, defaults = registry.MANIFESTS[identifier]
    version = package["package"]["version"]
    allowed = {"=" + version} if "-" in version else {"0.4", version, "=" + version}
    if dependency["version"] not in allowed:
        return False
    if set(dependency.get("features", [])) != set(features):
        return False
    if dependency.get("default-features", True) != defaults:
        return False
    return set(features).issubset(package["features"])


def dependency_matches(package: dict, identifier: str, dependency: dict) -> bool:
    """Apply the historical or current dependency contract to a declaration."""
    if identifier in registry.HISTORICAL:
        return dependency["version"] == "0.3" and set(
            dependency.get("features", [])
        ) == set(registry.HISTORICAL[identifier])
    return live_dependency_matches(package, identifier, dependency)


def validate_manifest(package: dict, example) -> None:
    """Compare parsed dependency declarations with their historical or live role."""
    dependencies = parsed_dependencies(example)
    validate_quickstart_dependencies(dependencies, example)
    try:
        valid = dependency_matches(
            package, example.identifier, dependencies["diesel-cte-ext"]
        )
    except (KeyError, AttributeError, TypeError) as error:
        raise example.fail("missing or malformed dependency declaration") from error
    if not valid:
        raise example.fail(
            "dependency version, backend, defaults or async migration contract changed"
        )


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

"""Validate documentation contracts and generate the warmed execution crate.

Run ``python3 scripts/test_documentation_contracts.py --prepare`` before Cargo
warm-up, then ``--check`` before the offline measured test execution.

The documentation contract Make targets call this entrypoint before warm-up and
measured execution. It combines loader records, registry dispositions and
manifest checks, supplying the real Make resolver only at the CLI boundary.
The prepare action delegates filesystem writes to generation.py, the check
action reports validated counts, and locations maps failures to maintained text.
"""

import argparse
import shlex
import subprocess
import tomllib
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from documentation_contracts import registry
from documentation_contracts.generation import prepare
from documentation_contracts.loader import Example, load
from documentation_contracts.manifests import require_language, validate_manifest


def validate_inventory(examples: dict[str, Example]) -> None:
    """Require every loaded identifier to have an explicit semantic disposition.

    Parameters
    ----------
    examples : dict[str, Example]
        Validated examples indexed by their unique maintained identifiers.

    Raises
    ------
    ValueError
        An example is unknown, untested or missing from the maintained documents.
    """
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


def validate_backend_features(features: dict[str, list[str]], backend: str) -> None:
    """Require the synchronous backend edge and its weak optional async edge.

    Parameters
    ----------
    features : dict[str, list[str]]
        Cargo feature declarations to check against the backend contract.
    backend : str
        Backend name, either postgres or sqlite.

    Raises
    ------
    ValueError
        Backend declarations enable edges outside the accepted contract.
    """
    expected = {f"diesel/{backend}", f"diesel-async?/{backend}"}
    if set(features[backend]) != expected:
        raise ValueError(
            f"Cargo.toml: {backend} must select only its backend and weak async edge"
        )


def validate_package(package: dict[str, Any]) -> None:
    """Check the package-wide MSRV and independent backend feature contracts.

    Parameters
    ----------
    package : dict[str, Any]
        Parsed root Cargo manifest with package, dependency and feature tables.

    Raises
    ------
    ValueError
        The package MSRV, defaults or optional backend activation has changed.
    """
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
    """Require the maintained guides to state the checked package MSRV.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.

    Raises
    ------
    ValueError
        A maintained guide no longer states the package MSRV.
    OSError
        Required repository files cannot be read or written.
    """
    for name in ("README.md", "docs/users-guide.md", "docs/v0-4-0-migration-guide.md"):
        if "Rust 1.88" not in (root / name).read_text():
            raise ValueError(f"{name}: Rust 1.88 MSRV guarantee is missing")


def validate_example(
    root: Path,
    package: dict[str, Any],
    example: Example,
    resolve_make_target: Callable[[str], None],
) -> None:
    """Dispatch one example to its explicitly registered semantic contract.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.
    package : dict[str, Any]
        Parsed root Cargo manifest with package, dependency and feature tables.
    example : Example
        Parsed maintained example retaining its body and source location.
    resolve_make_target : Callable[[str], None]
        Explicit adapter invoked once per documented Make target.

    Raises
    ------
    ValueError
        The example violates its semantic contract or command resolution fails.
    """
    if example.identifier in registry.RUST:
        require_language(
            example, ("rust", "rust,no_run"), "expected a compiled Rust example"
        )
        return
    if example.identifier in registry.COMMANDS:
        validate_commands(root, example, resolve_make_target)
        return
    validate_manifest(package, example)


def validate(
    root: Path,
    resolve_make_target: Callable[[str], None],
) -> dict[str, Example]:
    """Validate maintained documents and resolve their allowlisted command targets.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.
    resolve_make_target : Callable[[str], None]
        Explicit adapter invoked once per documented Make target.

    Returns
    -------
    dict[str, Example]
        Validated maintained examples, after resolving their command targets.

    Raises
    ------
    ValueError
        Inventory, package, example or injected command-target validation fails.
    OSError
        Required repository files cannot be read or written.
    """
    examples = load(root)
    validate_inventory(examples)
    package = tomllib.loads((root / "Cargo.toml").read_text())
    validate_package(package)
    validate_msrv_documents(root)
    for example in examples.values():
        validate_example(root, package, example, resolve_make_target)
    return examples


def parsed_commands(example: Example) -> list[list[str]]:
    """Parse command words without invoking any extracted shell content.

    Parameters
    ----------
    example : Example
        Parsed maintained example retaining its body and source location.

    Returns
    -------
    list[list[str]]
        Parsed command words that have not been executed.

    Raises
    ------
    ValueError
        The fence language or shell word syntax is invalid.
    """
    require_language(example, ("bash",), "expected bash command list")
    try:
        return [shlex.split(line) for line in example.body.splitlines() if line.strip()]
    except ValueError as error:
        raise example.fail(f"malformed documented command: {error}") from error


def validate_make_command(
    example: Example,
    target: str,
    resolve_make_target: Callable[[str], None],
) -> None:
    """Resolve an allowlisted target through the explicit process adapter.

    Parameters
    ----------
    example : Example
        Parsed maintained example retaining its body and source location.
    target : str
        Allowlisted Make target to resolve.
    resolve_make_target : Callable[[str], None]
        Explicit adapter invoked once per documented Make target.

    Raises
    ------
    ValueError
        The injected resolver raises a launch or exit failure with its cause retained.
    """
    try:
        resolve_make_target(target)
    except (OSError, subprocess.CalledProcessError) as error:
        raise example.fail(f"documented Make target {target} is unavailable") from error


def validate_command_target(
    root: Path,
    example: Example,
    command: list[str],
    resolve_make_target: Callable[[str], None],
) -> None:
    """Check the maintained executable or Make target owning an allowed command.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.
    example : Example
        Parsed maintained example retaining its body and source location.
    command : list[str]
        Already allowlisted command words without shell evaluation.
    resolve_make_target : Callable[[str], None]
        Explicit adapter invoked once per documented Make target.

    Raises
    ------
    ValueError
        The example program is absent or injected target resolution fails.
    """
    if command[0] == "cargo":
        if not (root / "examples" / (command[-1] + ".rs")).is_file():
            raise example.fail("documented example target does not exist")
        return
    validate_make_command(example, command[-1], resolve_make_target)


def validate_commands(
    root: Path,
    example: Example,
    resolve_make_target: Callable[[str], None],
) -> None:
    """Parse commands into an allowlisted invocation and inspect owning fixtures.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.
    example : Example
        Parsed maintained example retaining its body and source location.
    resolve_make_target : Callable[[str], None]
        Explicit adapter invoked once per documented Make target.

    Raises
    ------
    ValueError
        Words differ from the allowlist or a command target cannot be resolved.
    """
    commands = parsed_commands(example)
    if commands != registry.COMMANDS[example.identifier]:
        raise example.fail("command differs from its controlled execution disposition")
    for command in commands:
        validate_command_target(root, example, command, resolve_make_target)


def run_make_target(root: Path, target: str) -> None:
    """Resolve a Make target at the command-line composition boundary.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.
    target : str
        Allowlisted Make target to resolve.

    Raises
    ------
    OSError
        Make cannot be launched.
    subprocess.CalledProcessError
        Make refuses the target or reports another resolution failure.
    """
    subprocess.run(
        ["make", "--dry-run", target],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def main() -> None:
    """Validate the repository and optionally prepare compilation inputs.

    Notes
    -----
    The command-line edge supplies the real Make resolver. For example,
    ``--root . --prepare`` validates the current repository and writes its
    warm-up workspaces beneath ``target/documentation-contracts``. The ``--check``
    action reports the number of validated examples without generating files.

    Raises
    ------
    ValueError
        A maintained contract or command-target resolution fails.
    OSError
        Repository inputs cannot be read or generated outputs cannot be written.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--locations", action="store_true")
    args = parser.parse_args()
    examples = validate(args.root, partial(run_make_target, args.root))
    if args.check:
        print(f"Validated {len(examples)} documentation examples.")
    if args.prepare:
        prepare(args.root, examples)
    if args.locations:
        for example in examples.values():
            print(f"{example.path}:{example.line}: {example.identifier}")


if __name__ == "__main__":
    main()

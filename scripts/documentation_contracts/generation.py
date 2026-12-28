"""Generate warmable Cargo workspaces from validated maintained examples.

This module owns writes beneath target/documentation-contracts. Its inputs are
validated examples supplied by the documentation gate entrypoint. Generation
retains root lockfile versions and resolves the caller's repository path once
before constructing either the execution crate or downstream consumer manifests.
"""

import json
import tomllib
from pathlib import Path

from documentation_contracts import registry, rust
from documentation_contracts.loader import Example


def render_workspace_manifest(
    root: Path, candidate_version: str, pgtestkit: str
) -> str:
    """Render the execution workspace without reading or writing files.

    Parameters
    ----------
    root : Path
        Resolved repository path to encode as a TOML dependency string.
    candidate_version : str
        Exact package version selected by validated root metadata.
    pgtestkit : str
        Worker-compatible dependency requirement from the root manifest.

    Returns
    -------
    str
        Complete Cargo manifest retaining the execution feature and profile contract.
    """
    encoded_root = encode_root(root)
    return f'''[package]
name = "documentation-contracts"
version = "0.0.0"
edition = "2024"
publish = false
[workspace]
resolver = "2"
[dependencies]
diesel-cte-ext = {{ path = {encoded_root}, version = "={candidate_version}", features = ["async"] }}
diesel = {{ version = "2.4", features = ["sqlite", "postgres"] }}
diesel-async = {{ version = "0.10", features = ["postgres", "tokio"] }}
tokio = {{ version = "1", features = ["rt-multi-thread"] }}
pgtestkit = {{ version = "{pgtestkit}", features = ["diesel-support"] }}
[profile.dev]
debug = 0
incremental = false
'''


def encode_root(root: Path) -> str:
    """Encode a repository path using TOML-compatible JSON basic string escapes.

    Parameters
    ----------
    root : Path
        Path whose spelling must survive TOML decoding.

    Returns
    -------
    str
        Quoted path preserving Unicode and escaping control characters.
    """
    # TOML has no JSON surrogate pairs, so retain non-BMP characters directly.
    return json.dumps(str(root), ensure_ascii=False).replace("\x7f", r"\u007f")


def render_consumer_manifest(root: Path, identifier: str, body: str) -> str:
    """Render a consumer around its exact maintained dependency declaration.

    Parameters
    ----------
    root : Path
        Resolved repository dependency path.
    identifier : str
        Registered example identifier used as the consumer package name.
    body : str
        Exact maintained TOML fence body.

    Returns
    -------
    str
        Resolver-2 consumer manifest with a repository patch declaration.
    """
    header = f'[package]\nname = "{identifier}"\nversion = "0.0.0"\nedition = "2024"\nrust-version = "1.88"\n[workspace]\nresolver = "2"\n'
    patch = f"\n[patch.crates-io]\ndiesel-cte-ext = {{ path = {encode_root(root)} }}\n"
    return header + body + patch


def copy_lockfile(lock: bytes, destination: Path) -> None:
    """Persist the root lockfile bytes without newline conversion.

    Parameters
    ----------
    lock : bytes
        Original root lockfile contents.
    destination : Path
        Existing workspace directory receiving Cargo.lock.

    Raises
    ------
    OSError
        The destination lockfile cannot be written.
    """
    (destination / "Cargo.lock").write_bytes(lock)


def write_consumers(
    output: Path, root: Path, examples: dict[str, Example], lock: bytes
) -> None:
    """Write each documented consumer and its original lockfile.

    Parameters
    ----------
    output : Path
        Prepared execution workspace directory.
    root : Path
        Resolved repository path passed to the pure manifest renderer.
    examples : dict[str, Example]
        Validated maintained examples indexed by identifier.
    lock : bytes
        Original root lockfile bytes.

    Raises
    ------
    OSError
        A consumer directory or source file cannot be written.
    """
    for identifier in registry.MANIFESTS:
        consumer = output / "consumers" / identifier
        (consumer / "src").mkdir(parents=True, exist_ok=True)
        content = render_consumer_manifest(root, identifier, examples[identifier].body)
        (consumer / "Cargo.toml").write_text(content, encoding="utf-8")
        copy_lockfile(lock, consumer)
        (consumer / "src/main.rs").write_text(
            "//! Resolve the dependency declaration from maintained documentation.\nfn main() {}\n",
            encoding="utf-8",
        )


def write_library(output: Path, examples: dict[str, Example]) -> None:
    """Write executable Rust contracts from the validated Markdown bodies.

    Parameters
    ----------
    output : Path
        Execution workspace directory receiving src/lib.rs.
    examples : dict[str, Example]
        Validated maintained Rust examples indexed by identifier.

    Raises
    ------
    OSError
        The source directory or library file cannot be written.
    """
    (output / "src").mkdir(parents=True, exist_ok=True)
    modules = [rust.module(examples[key]) for key in sorted(registry.RUST)]
    (output / "src/lib.rs").write_text(
        rust.PREAMBLE + "\n".join(modules) + "}\n", encoding="utf-8"
    )


def prepare(root: Path, examples: dict[str, Example]) -> None:
    """Generate Cargo inputs directly from maintained documentation examples.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.
    examples : dict[str, Example]
        Validated examples indexed by their unique maintained identifiers.

    Raises
    ------
    OSError
        Required repository files cannot be read or written.
    tomllib.TOMLDecodeError
        The root manifest cannot be parsed.
    """
    root = root.resolve()
    root_package = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))
    lock = (root / "Cargo.lock").read_bytes()
    manifest = render_workspace_manifest(
        root,
        root_package["package"]["version"],
        root_package["dev-dependencies"]["pgtestkit"]["version"],
    )
    output = root / "target/documentation-contracts"
    output.mkdir(parents=True, exist_ok=True)
    (output / "Cargo.toml").write_text(manifest, encoding="utf-8")
    copy_lockfile(lock, output)
    write_consumers(output, root, examples, lock)
    write_library(output, examples)

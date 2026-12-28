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
    # JSON basic strings share TOML escapes. Keep non-BMP characters intact
    # because TOML does not accept JSON surrogate pairs.
    encoded_root = json.dumps(str(root), ensure_ascii=False).replace("\x7f", r"\u007f")
    output = root / "target/documentation-contracts"
    (output / "src").mkdir(parents=True, exist_ok=True)
    root_package = tomllib.loads((root / "Cargo.toml").read_text(encoding="utf-8"))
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
diesel-cte-ext = {{ path = {encoded_root}, version = "={candidate_version}", features = ["async"] }}
diesel = {{ version = "2.4", features = ["sqlite", "postgres"] }}
diesel-async = {{ version = "0.10", features = ["postgres", "tokio"] }}
tokio = {{ version = "1", features = ["rt-multi-thread"] }}
pgtestkit = {{ version = "{pgtestkit}", features = ["diesel-support"] }}
[profile.dev]
debug = 0
incremental = false
'''
    (output / "Cargo.toml").write_text(manifest, encoding="utf-8")
    lock = (root / "Cargo.lock").read_text(encoding="utf-8")
    (output / "Cargo.lock").write_text(lock, encoding="utf-8")
    for identifier in registry.MANIFESTS:
        consumer = output / "consumers" / identifier
        (consumer / "src").mkdir(parents=True, exist_ok=True)
        content = f'[package]\nname = "{identifier}"\nversion = "0.0.0"\nedition = "2024"\nrust-version = "1.88"\n[workspace]\nresolver = "2"\n'
        content += examples[identifier].body
        content += (
            f"\n[patch.crates-io]\ndiesel-cte-ext = {{ path = {encoded_root} }}\n"
        )
        (consumer / "Cargo.toml").write_text(content, encoding="utf-8")
        (consumer / "Cargo.lock").write_text(lock, encoding="utf-8")
        (consumer / "src/main.rs").write_text(
            "//! Resolve the dependency declaration from maintained documentation.\nfn main() {}\n",
            encoding="utf-8",
        )
    modules = [rust.module(examples[key]) for key in sorted(registry.RUST)]
    (output / "src/lib.rs").write_text(
        rust.PREAMBLE + "\n".join(modules) + "}\n", encoding="utf-8"
    )

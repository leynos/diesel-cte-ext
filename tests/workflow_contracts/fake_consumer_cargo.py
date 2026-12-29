"""Supply deterministic Cargo responses for packaged_consumer_cli_test.

Create an archive from the test checkout and answer the qualification
runner's commands inside each consumer. Omit the archive or report an
unrelated PostgreSQL test to exercise the CLI's two failure paths.
"""

import os
import sys
import tarfile
import tomllib
from pathlib import Path


def _package() -> None:
    """Store the checkout manifest at Cargo's expected archive path."""
    manifest = Path("Cargo.toml")
    package = tomllib.loads(manifest.read_text(encoding="utf-8"))["package"]
    name = f"{package['name']}-{package['version']}"
    target = Path(os.environ["CARGO_TARGET_DIR"]) / "package"
    target.mkdir(parents=True)
    with tarfile.open(target / f"{name}.crate", "w:gz") as archive:
        archive.add(manifest, arcname=f"{name}/Cargo.toml")


def _tree(case: str) -> None:
    """Emit the normal tree for one synchronous backend."""
    native = {
        "sqlite-baseline": "libsqlite3-sys v0.40.0|pkg-config",
        "sqlite-bundled": "libsqlite3-sys v0.39.1|bundled",
        "postgres-baseline": "pq-sys v0.7.10|pkg-config",
    }
    backend = case.split("-")[0]
    manifest = tomllib.loads(Path("Cargo.toml").read_text(encoding="utf-8"))
    requirement = manifest["dependencies"]["diesel-cte-ext"]["version"]
    if not requirement.startswith("="):
        raise ValueError(f"consumer needs an exact version, got {requirement}")
    print(f"diesel-cte-ext v{requirement[1:]}|{backend}")
    print(f"diesel v2.4.1|{backend}")
    print(native[case])


def _respond(scenario: str, command: str) -> None:
    """Reject unknown commands instead of faking a successful invocation."""
    case = Path.cwd().parent.name
    match command:
        case "package":
            if scenario != "missing-archive":
                _package()
        case "--version":
            print("cargo 1.99.1")
        case "generate-lockfile":
            Path("Cargo.lock").write_text(
                '[[package]]\nname="diesel"\nversion="2.4.1"\n'
                'source="registry+https://github.com/rust-lang/crates.io-index"\n'
            )
        case "tree":
            _tree(case)
        case "test":
            name = "recursive_sequence_returns_rows"
            if case == "postgres-baseline":
                name = (
                    "other"
                    if scenario == "wrong-test"
                    else "builds_postgres_recursive_cte_sql"
                )
            print(f"test tests::{name} ... ok")
        case "rustc":
            print("rustc 1.99.1")
        case _:
            raise ValueError(f"unexpected Cargo command {command}")


if __name__ == "__main__":
    _respond(sys.argv[1], sys.argv[2])

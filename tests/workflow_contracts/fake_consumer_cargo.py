"""Supply deterministic Cargo responses for packaged consumer contract tests.

Create an archive from the test checkout and answer the qualification
runner's commands inside each consumer. Omit the archive, report an unrelated
PostgreSQL test, fail the PostgreSQL test, or mark it ignored to exercise the
CLI's failure paths, and emit complete synchronous or asynchronous dependency
trees for all five fixtures.
"""

import os
import sys
import tarfile
import tomllib
from pathlib import Path

NATIVE = {
    "sqlite-baseline": "libsqlite3-sys v0.40.0|pkg-config",
    "sqlite-bundled": "libsqlite3-sys v0.39.1|bundled",
    "sqlite-async": "libsqlite3-sys v0.40.0|pkg-config",
    "postgres-baseline": "pq-sys v0.7.10|pkg-config",
    "postgres-async": "pq-sys v0.7.10|pkg-config",
}
ASYNC_STACK = {
    "sqlite-async": (
        "diesel-async v0.10.1|async-connection-wrapper,sqlite,sync-connection-wrapper,tokio",
        "tokio v1.54.1|default,macros,rt,rt-multi-thread",
    ),
    "postgres-async": (
        "diesel-async v0.10.1|async-connection-wrapper,postgres,tokio,tokio-postgres",
        "tokio v1.54.1|bytes,default,io-util,macros,net,rt,rt-multi-thread,time",
        "tokio-postgres v0.7.19|default,runtime",
    ),
}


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
    """Emit the normal tree for one synchronous or asynchronous backend."""
    backend = case.split("-")[0]
    manifest = tomllib.loads(Path("Cargo.toml").read_text(encoding="utf-8"))
    requirement = manifest["dependencies"]["diesel-cte-ext"]["version"]
    if not requirement.startswith("="):
        raise ValueError(f"consumer needs an exact version, got {requirement}")
    features = manifest["dependencies"]["diesel-cte-ext"]["features"]
    rendered = ",".join(sorted(features))
    print(f"diesel-cte-ext v{requirement[1:]}|{rendered}")
    print(f"diesel v2.4.1|{backend},std")
    print(NATIVE[case])
    for package in ASYNC_STACK.get(case, ()):
        print(package)


def _test_name(case: str, scenario: str) -> str:
    """Return the named test the fixture is expected to run."""
    if scenario == "wrong-test" and case == "postgres-baseline":
        return "other"
    return "recursive_sequence_returns_rows"


def _run_test(case: str, scenario: str) -> None:
    """Emit the named test outcome and model PostgreSQL execution failures."""
    name = _test_name(case, scenario)
    if case == "postgres-baseline" and scenario == "test-failure":
        print(f"test tests::{name} ... FAILED")
        raise SystemExit(1)
    outcome = "ignored" if case == "postgres-baseline" and scenario == "test-skipped" else "ok"
    print(f"test tests::{name} ... {outcome}")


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
            _run_test(case, scenario)
        case "rustc":
            print("rustc 1.99.1")
        case _:
            raise ValueError(f"unexpected Cargo command {command}")


if __name__ == "__main__":
    _respond(sys.argv[1], sys.argv[2])

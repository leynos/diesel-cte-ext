#!/usr/bin/env bash
# Execute a SQLite recursive CTE from the exact published registry version.
set -euo pipefail
[[ $# == 1 && $1 =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || exit 2
version=$1
repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# Build output belongs under target, including disposable registry consumers.
mkdir -p "$repo_root/target"
work=$(mktemp -d "$repo_root/target/release-consumer.XXXXXX")
trap 'rm -rf "$work"' EXIT
mkdir "$work/src"
cat >"$work/Cargo.toml" <<MANIFEST
[package]
name = "release-consumer"
version = "0.0.0"
edition = "2024"
rust-version = "1.88"
[dependencies]
diesel-cte-ext = { version = "=$version", default-features = false, features = ["sqlite"] }
diesel = { version = "2.4", default-features = false, features = ["sqlite"] }
[workspace]
resolver = "2"
MANIFEST
# The shipped consumer source executes through the public extension API.
cp "$repo_root/tests/packaged_consumer/sqlite-baseline/src/lib.rs" "$work/src/lib.rs"
(
    cd "$work"
    cargo fetch
    cargo test --offline --all-targets --no-run
    cargo test --offline --all-targets
)

#!/usr/bin/env bash
# Install the locked pgtestkit release archive and publish its pg_worker.
#
# Command unit: given the validated version, workspace root and destination,
# serializes cache preparation with an exclusive lock, installs the matching
# archive when the cache is absent or stale, verifies the sibling pgtestkit
# version and worker digest stamp, and atomically publishes pg_worker.
# The version query is a separate unit in resolve_pgtestkit_version.sh.
#
# Usage: prepare_pg_worker.sh <version> <workspace-root> <pg_worker-output>
set -euo pipefail

cargo_override="${CARGO:-cargo}"
# The Makefile's CARGO may name an executable (possibly with spaces in its
# path) or a command with a toolchain selector (`cargo +stable`). Treat an
# existing executable path as the whole command; otherwise split the value into
# a command and its arguments, as the Makefile did before this script existed.
if [ -x "$cargo_override" ]; then
  cargo_command=("$cargo_override")
else
  # shellcheck disable=SC2206 # a deliberate word split of a command override
  cargo_command=($cargo_override)
fi
if [ "${#cargo_command[@]}" -eq 0 ]; then
  printf 'the Cargo command is empty\n' >&2
  exit 1
fi
version="${1:?version is required}"
workspace="${2:?workspace root is required}"
output_path="${3:?pg_worker output path is required}"

mkdir -p "$workspace/target"
lock="$workspace/target/.pgtestkit-$version.lock"
exec 9>"$lock"
if ! flock -w 900 9; then
  printf 'timed out waiting for pgtestkit release lock %s\n' "$lock" >&2
  exit 1
fi

release_dir="$workspace/target/pgtestkit-$version"
testkit="$release_dir/pgtestkit"
worker="$release_dir/pg_worker"
stamp="$release_dir/.install-stamp"
tmp=""

cleanup() {
  if [ -n "$tmp" ]; then
    rm -f "$tmp"
  fi
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

worker_digest() {
  local file="$1" hash_output digest
  if ! hash_output="$(sha256sum "$file")"; then
    printf 'failed to hash pg_worker at %s\n' "$file" >&2
    return 1
  fi
  digest="${hash_output%% *}"
  if [ -z "$digest" ]; then
    printf 'empty digest for pg_worker at %s\n' "$file" >&2
    return 1
  fi
  printf '%s\n' "$digest"
}

needs_install=0
if [ ! -x "$testkit" ] || [ ! -x "$worker" ]; then
  needs_install=1
fi
installed="$(if [ -x "$testkit" ]; then "$testkit" --version 2>/dev/null || true; fi)"
if [ "$installed" != "pgtestkit $version" ]; then
  needs_install=1
fi
digest=""
if [ -x "$worker" ]; then
  digest="$(worker_digest "$worker")"
fi
if [ -z "$digest" ] || [ ! -f "$stamp" ] ||
  [ "$(cat "$stamp")" != "pgtestkit $version $digest" ]; then
  needs_install=1
fi
if [ "$needs_install" = 1 ]; then
  rm -rf "$release_dir"
  "${cargo_command[@]}" binstall --no-confirm --install-path "$release_dir" \
    --strategies crate-meta-data "pgtestkit@=$version"
fi

installed="$(if [ -x "$testkit" ]; then "$testkit" --version 2>/dev/null || true; fi)"
if [ "$installed" != "pgtestkit $version" ]; then
  printf 'pgtestkit version mismatch: expected pgtestkit %s, found %s\n' \
    "$version" "$installed" >&2
  exit 1
fi
if [ ! -x "$worker" ]; then
  printf 'pg_worker was not installed in the pgtestkit archive at %s\n' \
    "$worker" >&2
  exit 1
fi
digest="$(worker_digest "$worker")"
tmp="$release_dir/.install-stamp.tmp.$$"
printf 'pgtestkit %s %s\n' "$version" "$digest" > "$tmp"
mv -f "$tmp" "$stamp"
tmp=""

mkdir -p "$(dirname "$output_path")"
if [ ! -x "$output_path" ] || ! cmp -s "$worker" "$output_path"; then
  tmp="$(mktemp "$(dirname "$output_path")/.pg_worker.XXXXXX")"
  install -m 0755 "$worker" "$tmp"
  mv -f "$tmp" "$output_path"
  tmp=""
fi

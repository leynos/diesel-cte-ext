#!/usr/bin/env bash
# Build and prepare the pinned embedded PostgreSQL runtime for the fixture gate.
#
# `make prepare-embedded-postgres` calls this with the target directory, output
# path, and the RUSTFLAGS the Makefile composed. The work does not fit in a Make
# recipe (checkmake caps a target body at five lines), and the manifest lookup
# is the same one `prepare-pg-worker` performs, so both live here where they can
# be read and tested.
#
# Usage:
#   prepare_embedded_postgres.sh --base DIR --runtime-dir DIR \
#     --setup-path PATH --worker-path PATH --target-dir DIR \
#     --profile PROFILE --build-dir DIR [--aliases-script COMMAND] \
#     [--jobs JOBS] [--version-req REQ] [--cargo CARGO] [--rustflags FLAGS]
#
# Every failure stops the script, so the caller need not inspect statuses.

set -euo pipefail

fail() {
  printf 'prepare-embedded-postgres: %s\n' "$1" >&2
  exit 1
}

base=
runtime_dir=
setup_path=
worker_path=
aliases_script=
target_dir=
profile=dev
build_dir=debug
jobs=
version_req="=18.6.1"
cargo=cargo
rustflags=

while [ "$#" -gt 0 ]; do
  case "$1" in
    --base) base=$2; shift 2 ;;
    --runtime-dir) runtime_dir=$2; shift 2 ;;
    --setup-path) setup_path=$2; shift 2 ;;
    --worker-path) worker_path=$2; shift 2 ;;
    --aliases-script) aliases_script=$2; shift 2 ;;
    --target-dir) target_dir=$2; shift 2 ;;
    --profile) profile=$2; shift 2 ;;
    --build-dir) build_dir=$2; shift 2 ;;
    --jobs) jobs=$2; shift 2 ;;
    --version-req) version_req=$2; shift 2 ;;
    --cargo) cargo=$2; shift 2 ;;
    --rustflags) rustflags=$2; shift 2 ;;
    *) fail "unknown argument: $1" ;;
  esac
done

for required in base runtime_dir setup_path worker_path target_dir; do
  if [ -z "${!required}" ]; then
    fail "missing --${required//_/-}"
  fi
done

# The Makefile's CARGO may name an executable (possibly with spaces in its
# path) or a command with a toolchain selector (`cargo +stable`). Treat an
# existing path as the whole executable, and otherwise split the value into a
# command and its arguments.
if [ -x "$cargo" ]; then
  cargo_command=("$cargo")
else
  # shellcheck disable=SC2206 # a deliberate word split of a command override
  cargo_command=($cargo)
fi
if [ "${#cargo_command[@]}" -eq 0 ]; then
  fail 'the Cargo command is empty'
fi

# Resolve the locked package manifest once, so this build and `pg_worker`'s
# build cannot disagree about which package they use.
manifest_path=$(
  "${cargo_command[@]}" metadata --format-version 1 --locked |
    jq -r 'first(.packages[] | select(.name == "pg-embed-setup-unpriv") | .manifest_path)'
) || fail 'cargo metadata failed'
if [ -z "$manifest_path" ]; then
  fail 'pg-embed-setup-unpriv has no manifest path'
fi

# shellcheck disable=SC2086 # jobs is a deliberate word list, as in the Makefile
RUSTFLAGS="$rustflags" "${cargo_command[@]}" build --locked --manifest-path "$manifest_path" \
  --bin pg_embedded_setup_unpriv --profile "$profile" \
  --target-dir "$target_dir" $jobs
install -m 0755 "$target_dir/$build_dir/pg_embedded_setup_unpriv" "$setup_path"

# A scratch data directory keeps the fixtures' own cluster state and randomly
# generated passwords untouched.
PG_EMBEDDED_WORKER="$worker_path" \
  PG_RUNTIME_DIR="$runtime_dir" \
  PG_DATA_DIR="$base/setup-data" \
  PG_VERSION_REQ="$version_req" \
  TZ=UCT \
  "$setup_path"

# shellcheck disable=SC2086 # the Makefile supplies a command and its arguments
$aliases_script "$runtime_dir"

rm -rf "$base/setup-data"

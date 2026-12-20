#!/usr/bin/env bash
# Resolve and validate the single locked pgtestkit version for worker provisioning.
#
# Query unit: reads locked workspace metadata through $CARGO, confirms the
# feature-isolation fixture lockfile resolves the same single version, and
# prints that version to stdout. It performs no locking, installation or
# publication. Diagnostics go to stderr.
#
# Usage: resolve_pgtestkit_version.sh <fixture-lockfile>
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
fixture_lock="${1:?fixture lockfile path is required}"

root_versions="$(
  "${cargo_command[@]}" metadata --format-version 1 --locked |
    jq -r '.packages[] | select(.name == "pgtestkit") | .version'
)"
if [ -z "$root_versions" ]; then
  printf 'pgtestkit version not found in locked workspace metadata\n' >&2
  exit 1
fi
root_version_list="$(printf '%s' "$root_versions" | tr '\n' ' ')"
root_version_list="${root_version_list% }"
case "$root_version_list" in
  *" "*)
    printf 'multiple pgtestkit versions in locked workspace metadata: %s\n' \
      "$root_version_list" >&2
    exit 1
    ;;
esac
version="$root_version_list"

fixture_versions="$(
  sed -n '/^name = "pgtestkit"$/{n;s/^version = "\(.*\)"$/\1/p;}' \
    "$fixture_lock"
)"
if [ -z "$fixture_versions" ]; then
  printf 'pgtestkit version not found in fixture lockfile %s\n' "$fixture_lock" >&2
  exit 1
fi
fixture_version_list="$(printf '%s' "$fixture_versions" | tr '\n' ' ')"
fixture_version_list="${fixture_version_list% }"
if [ "$fixture_version_list" != "$version" ]; then
  printf 'pgtestkit version mismatch: root %s, fixture lockfile %s (%s)\n' \
    "$version" "$fixture_version_list" "$fixture_lock" >&2
  exit 1
fi

printf '%s\n' "$version"

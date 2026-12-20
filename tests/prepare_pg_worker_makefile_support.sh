#!/usr/bin/env bash
# Fixtures and assertions for the `prepare-pg-worker` Makefile contract tests.
#
# Creates the scratch workspace and initial fixture lockfile, and provides the
# make runner, command-log assertions, release-cache paths and archive fixture
# helpers. Fake executables live in `prepare_pg_worker_makefile_doubles.sh`,
# sourced next by `prepare_pg_worker_makefile.sh`; not executed directly.

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

fake_bin="$scratch/bin"
workspace="$scratch/workspace"
log_file="$scratch/calls.log"
stderr_file="$scratch/stderr.log"

write_fixture_lock_versions() {
  mkdir -p "$workspace/tests/feature_isolation"
  {
    printf 'version = 4\n'
    for version in "$@"; do
      printf '\n[[package]]\nname = "pgtestkit"\nversion = "%s"\n' "$version"
    done
  } > "$workspace/tests/feature_isolation/Cargo.lock"
}

write_fixture_lock_version() {
  write_fixture_lock_versions "$1"
}

mkdir -p "$fake_bin" "$workspace"
write_fixture_lock_version 0.9.0
: > "$log_file"

run_make() {
  env --default-signal=HUP,INT,TERM \
    PATH="$fake_bin:$PATH" \
    PG_WORKER_TEST_LOG="$log_file" \
    CARGO_BUILD_TARGET="$PG_WORKER_TEST_BUILD_TARGET" \
    make -f "$repo_root/Makefile" CURDIR="$workspace" "$@"
}

assert_log_contains() {
  local expected="$1"
  if ! grep -F -- "$expected" "$log_file" >/dev/null; then
    printf 'expected log to contain: %s\n' "$expected" >&2
    printf 'actual log:\n' >&2
    cat "$log_file" >&2
    exit 1
  fi
}

assert_log_excludes() {
  local unexpected="$1"
  if grep -F -- "$unexpected" "$log_file" >/dev/null; then
    printf 'expected log to exclude: %s\n' "$unexpected" >&2
    printf 'actual log:\n' >&2
    cat "$log_file" >&2
    exit 1
  fi
}

assert_same_file() {
  local expected="$1"
  local actual="$2"
  if ! cmp -s "$expected" "$actual"; then
    printf 'expected %s to match %s\n' "$actual" "$expected" >&2
    exit 1
  fi
}

release_dir_for() {
  printf '%s/target/pgtestkit-%s\n' "$workspace" "$1"
}

reset_release_cache() {
  rm -rf "$(release_dir_for 0.9.0)" "$(release_dir_for 0.8.0)"
}

write_archive_install() {
  local archive_dir="$1"
  local installed_version="$2"

  mkdir -p "$archive_dir"
  cat > "$archive_dir/pgtestkit" << EOF
#!/usr/bin/env bash
set -euo pipefail
printf 'pgtestkit %s\n' '$installed_version'
EOF
  chmod 0755 "$archive_dir/pgtestkit"
  printf 'existing pg_worker\n' > "$archive_dir/pg_worker"
  chmod 0755 "$archive_dir/pg_worker"
}

write_install_stamp() {
  local archive_dir="$1"
  local version="$2"
  local digest
  digest="$(sha256sum "$archive_dir/pg_worker" | cut -d ' ' -f 1)"
  printf 'pgtestkit %s %s\n' "$version" "$digest" > "$archive_dir/.install-stamp"
}

write_stale_worker() {
  local output_path="$1"

  mkdir -p "$(dirname "$output_path")"
  printf 'stale pg_worker\n' > "$output_path"
  chmod 0755 "$output_path"
}

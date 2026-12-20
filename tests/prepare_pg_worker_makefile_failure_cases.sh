#!/usr/bin/env bash
# Failure-path cases for the `prepare-pg-worker` Makefile contract tests.
#
# Covers fetch, lockfile metadata, release-lock, checksum, binstall,
# post-install version and missing-worker failures. Sourced by
# `prepare_pg_worker_makefile.sh`; not executed directly.

assert_fetch_target_and_failed_fetch() {
  local output_path="$scratch/output/fetch/pg_worker"
  reset_release_cache

  : > "$log_file"
  PG_WORKER_TEST_BUILD_TARGET=aarch64-unknown-linux-gnu \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null
  test "$(head -n 1 "$log_file")" = \
    'cargo fetch --locked --target aarch64-unknown-linux-gnu'

  : > "$log_file"
  if PG_WORKER_TEST_FAIL_FETCH=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null 2>&1; then
    printf 'expected prepare-pg-worker to fail when cargo fetch fails\n' >&2
    exit 1
  fi
  assert_log_contains 'cargo fetch --locked'
  assert_log_excludes 'cargo metadata'
  assert_log_excludes 'cargo binstall'
}

assert_empty_version_stops_before_binstall() {
  local output_path="$scratch/output/empty-version/pg_worker"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_METADATA_JSON='{"packages":[]}' \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null 2>&1; then
    printf 'expected prepare-pg-worker to fail with an empty version\n' >&2
    exit 1
  fi

  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_excludes 'cargo binstall'
  test ! -e "$output_path"
}

assert_bad_jq_lookup_stops_before_binstall() {
  local output_path="$scratch/output/bad-jq/pg_worker"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_JQ_FAIL=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null 2>&1; then
    printf 'expected prepare-pg-worker to fail when jq lookup fails\n' >&2
    exit 1
  fi

  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_excludes 'cargo binstall'
  test ! -e "$output_path"
}

assert_failed_binstall_stops() {
  local output_path="$scratch/output/failed-binstall/pg_worker"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_FAIL_BINSTALL=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null 2>&1; then
    printf 'expected prepare-pg-worker to fail when cargo binstall fails\n' >&2
    exit 1
  fi

  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_contains 'cargo binstall'
  test ! -e "$output_path"
}

assert_flock_failure_stops_before_binstall() {
  local output_path="$scratch/output/flock-failure/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_FAIL_FLOCK=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file"; then
    printf 'expected prepare-pg-worker to fail when flock fails\n' >&2
    exit 1
  fi

  if ! grep -F -- \
    "timed out waiting for pgtestkit release lock $workspace/target/.pgtestkit-0.9.0.lock" \
    "$stderr_file" >/dev/null; then
    printf 'expected release-lock diagnostic, got:\n' >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  assert_log_excludes 'cargo binstall'
  test ! -e "$archive_dir"
  test ! -e "$output_path"
}

assert_existing_worker_checksum_failure_stops_before_reinstall() {
  local output_path="$scratch/output/checksum-existing/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  write_archive_install "$archive_dir" 0.9.0
  printf 'pgtestkit 0.9.0 stale-stamp\n' > "$archive_dir/.install-stamp"
  : > "$log_file"
  if PG_WORKER_TEST_FAIL_SHA256SUM=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file"; then
    printf 'expected prepare-pg-worker to fail when hashing the cached worker fails\n' >&2
    exit 1
  fi

  if ! grep -F -- "failed to hash pg_worker at $archive_dir/pg_worker" \
    "$stderr_file" >/dev/null; then
    printf 'expected cached-worker checksum diagnostic, got:\n' >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  assert_log_excludes 'cargo binstall'
  test "$(cat "$archive_dir/.install-stamp")" = 'pgtestkit 0.9.0 stale-stamp'
  test ! -e "$output_path"
}

assert_installed_worker_checksum_failure_stops_before_stamp() {
  local output_path="$scratch/output/checksum-installed/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_FAIL_SHA256SUM=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file"; then
    printf 'expected prepare-pg-worker to fail when hashing the installed worker fails\n' >&2
    exit 1
  fi

  if ! grep -F -- "failed to hash pg_worker at $archive_dir/pg_worker" \
    "$stderr_file" >/dev/null; then
    printf 'expected installed-worker checksum diagnostic, got:\n' >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  assert_log_contains 'cargo binstall'
  test ! -e "$archive_dir/.install-stamp"
  test ! -e "$output_path"
}

assert_post_install_version_mismatch_fails() {
  local output_path="$scratch/output/version-mismatch/pg_worker"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_INSTALLED_VERSION=0.8.0 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file"; then
    printf 'expected prepare-pg-worker to reject a version mismatch\n' >&2
    exit 1
  fi

  if ! grep -F -- \
    'pgtestkit version mismatch: expected pgtestkit 0.9.0, found pgtestkit 0.8.0' \
    "$stderr_file" >/dev/null; then
    printf 'expected version mismatch diagnostic, got:\n' >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  test ! -e "$output_path"
}

assert_missing_worker_fails() {
  local output_path="$scratch/output/missing-worker/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_NO_WORKER=1 \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file"; then
    printf 'expected prepare-pg-worker to fail without a pg_worker binary\n' >&2
    exit 1
  fi

  if ! grep -F -- \
    "pg_worker was not installed in the pgtestkit archive at $archive_dir/pg_worker" \
    "$stderr_file" >/dev/null; then
    printf 'expected missing worker diagnostic, got:\n' >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  test ! -e "$output_path"
}

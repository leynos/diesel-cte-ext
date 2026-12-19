#!/usr/bin/env bash
# Test cases for the `prepare-pg-worker` Makefile contract tests.
#
# Defines the install, reuse, repair, concurrency, signal and failure cases;
# sourced and invoked by `prepare_pg_worker_makefile.sh`.

assert_default_install_uses_locked_version() {
  local output_path="$scratch/output/default/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  test -x "$output_path"
  test -x "$archive_dir/pgtestkit"
  test -f "$archive_dir/.install-stamp"
  assert_same_file "$archive_dir/pg_worker" "$output_path"
  test "$(head -n 1 "$log_file")" = 'cargo fetch --locked --target host-tuple'
  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_contains "cargo binstall --no-confirm --install-path $archive_dir --strategies crate-meta-data pgtestkit@=0.9.0"
}

reject_fixture_lockfile_versions() {
  local name="$1"
  local expected="$2"
  shift 2
  local output_path="$scratch/output/fixture-lock-$name/pg_worker"
  reset_release_cache
  write_fixture_lock_versions "$@"

  : > "$log_file"
  if run_make PG_WORKER_PATH="$output_path" prepare-feature-isolation \
    >/dev/null 2>"$stderr_file"; then
    write_fixture_lock_version 0.9.0
    printf 'expected prepare-feature-isolation to reject fixture versions %s\n' "$*" >&2
    exit 1
  fi
  write_fixture_lock_version 0.9.0

  if ! grep -F -- "$expected" "$stderr_file" >/dev/null; then
    printf 'expected diagnostic %s, got:\n' "$expected" >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_excludes 'cargo binstall'
  test ! -e "$output_path"
}

assert_fixture_lockfile_mismatch_stops_before_fixture_run() {
  reject_fixture_lockfile_versions mismatch \
    'pgtestkit version mismatch: root 0.9.0, fixture lockfile 0.8.0' 0.8.0
}

assert_fixture_lockfile_multiple_versions_stop_before_fixture_run() {
  reject_fixture_lockfile_versions multiple \
    'pgtestkit version mismatch: root 0.9.0, fixture lockfile 0.9.0 0.8.0' \
    0.9.0 0.8.0
}

assert_multiple_root_versions_stop_before_binstall() {
  local output_path="$scratch/output/multiple-root/pg_worker"
  local metadata
  metadata='{"packages":[{"name":"pgtestkit","version":"0.9.0"},'
  metadata="${metadata}{\"name\":\"pgtestkit\",\"version\":\"0.8.0\"}]}"
  reset_release_cache

  : > "$log_file"
  if PG_WORKER_TEST_METADATA_JSON="$metadata" \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file"; then
    printf 'expected multiple root pgtestkit versions to be rejected\n' >&2
    exit 1
  fi
  if ! grep -F -- \
    'multiple pgtestkit versions in locked workspace metadata: 0.9.0 0.8.0' \
    "$stderr_file" >/dev/null; then
    printf 'expected multiple root version diagnostic, got:\n' >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_excludes 'cargo binstall'
  test ! -e "$output_path"
}

assert_existing_matching_install_is_reused() {
  local output_path="$scratch/output/reuse/pg_worker"
  reset_release_cache

  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null
  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  assert_log_contains 'cargo metadata --format-version 1 --locked'
  assert_log_excludes 'cargo binstall'
}

assert_stale_worker_is_replaced_from_cached_archive() {
  local output_path="$scratch/output/stale/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null
  write_stale_worker "$output_path"
  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  assert_log_excludes 'cargo binstall'
  assert_same_file "$archive_dir/pg_worker" "$output_path"
}

assert_non_executable_destination_is_restored() {
  local output_path="$scratch/output/non-executable/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null
  chmod 0644 "$output_path"
  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  assert_log_excludes 'cargo binstall'
  test -x "$output_path"
  assert_same_file "$archive_dir/pg_worker" "$output_path"
}

assert_tampered_archive_worker_is_reinstalled() {
  local output_path="$scratch/output/tampered/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null
  printf 'tampered pg_worker\n' > "$archive_dir/pg_worker"
  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  assert_log_contains "cargo binstall --no-confirm --install-path $archive_dir --strategies crate-meta-data pgtestkit@=0.9.0"
  assert_same_file "$archive_dir/pg_worker" "$output_path"
}

assert_missing_archive_worker_triggers_reinstall() {
  local output_path="$scratch/output/missing-archive-worker/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null
  rm -f "$archive_dir/pg_worker"
  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  assert_log_contains "cargo binstall --no-confirm --install-path $archive_dir --strategies crate-meta-data pgtestkit@=0.9.0"
  test -x "$archive_dir/pg_worker"
  test "$("$archive_dir/pgtestkit" --version)" = 'pgtestkit 0.9.0'
  assert_same_file "$archive_dir/pg_worker" "$output_path"
}

assert_mismatched_archive_is_replaced() {
  local output_path="$scratch/output/mismatch/pg_worker"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  write_archive_install "$archive_dir" 0.8.0
  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  assert_log_contains "cargo binstall --no-confirm --install-path $archive_dir --strategies crate-meta-data pgtestkit@=0.9.0"
  test "$("$archive_dir/pgtestkit" --version)" = 'pgtestkit 0.9.0'
  assert_same_file "$archive_dir/pg_worker" "$output_path"
}

assert_custom_worker_filename_is_installed() {
  local output_path="$scratch/output/custom/my-worker"
  local output_dir
  output_dir="$(dirname "$output_path")"
  local archive_dir
  archive_dir="$(release_dir_for 0.9.0)"
  reset_release_cache

  : > "$log_file"
  run_make PG_WORKER_PATH="$output_path" prepare-pg-worker >/dev/null

  test -x "$output_path"
  test ! -e "$output_dir/pg_worker"
  assert_same_file "$archive_dir/pg_worker" "$output_path"
  assert_log_contains "cargo binstall --no-confirm --install-path $archive_dir --strategies crate-meta-data pgtestkit@=0.9.0"
}

assert_concurrent_preparations_are_serialized() {
  local output_a="$scratch/output/concurrent-a/pg_worker"
  local output_b="$scratch/output/concurrent-b/pg_worker"
  local archive_dir rendezvous_dir
  local first_pid second_pid
  local first_status=0 second_status=0 binstall_count
  archive_dir="$(release_dir_for 0.9.0)"
  rendezvous_dir="$scratch/rendezvous"
  reset_release_cache
  rm -rf "$rendezvous_dir"
  mkdir -p "$rendezvous_dir"

  : > "$log_file"
  PG_WORKER_TEST_FLOCK_RENDEZVOUS="$rendezvous_dir" \
  PG_WORKER_TEST_BINSTALL_RENDEZVOUS="$rendezvous_dir" \
    run_make PG_WORKER_PATH="$output_a" prepare-pg-worker >/dev/null &
  first_pid=$!
  PG_WORKER_TEST_FLOCK_RENDEZVOUS="$rendezvous_dir" \
  PG_WORKER_TEST_BINSTALL_RENDEZVOUS="$rendezvous_dir" \
    run_make PG_WORKER_PATH="$output_b" prepare-pg-worker >/dev/null &
  second_pid=$!
  wait "$first_pid" || first_status=$?
  wait "$second_pid" || second_status=$?

  if [ "$first_status" != 0 ] || [ "$second_status" != 0 ]; then
    printf 'concurrent preparations did not complete through the rendezvous (first=%s, second=%s)\n' \
      "$first_status" "$second_status" >&2
    cat "$log_file" >&2
    exit 1
  fi
  binstall_count="$(grep -c -F -- 'cargo binstall' "$log_file" || true)"
  if [ "$binstall_count" != "1" ]; then
    printf 'expected one concurrent binstall, saw %s\n' "$binstall_count" >&2
    cat "$log_file" >&2
    exit 1
  fi
  test -x "$output_a"
  test -x "$output_b"
  assert_same_file "$archive_dir/pg_worker" "$output_a"
  assert_same_file "$archive_dir/pg_worker" "$output_b"
}

assert_signal_during_binstall_does_not_publish_worker() {
  local signal="$1"
  local expected_status="$2"
  local output_path="$scratch/output/signal-$signal/pg_worker"
  local ready_file="$scratch/binstall-shell-$signal.pid"
  local release_file="$scratch/binstall-release-$signal"
  local make_pid attempts status=0 shell_pid
  reset_release_cache
  rm -f "$ready_file" "$release_file"

  : > "$log_file"
  PG_WORKER_TEST_BINSTALL_READY_FILE="$ready_file" \
  PG_WORKER_TEST_BINSTALL_RELEASE_FILE="$release_file" \
    run_make PG_WORKER_PATH="$output_path" prepare-pg-worker \
    >/dev/null 2>"$stderr_file" &
  make_pid=$!
  attempts=0
  while [ ! -s "$ready_file" ]; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 400 ]; then
      printf 'binstall did not report its recipe shell for SIG%s\n' "$signal" >&2
      : > "$release_file"
      wait "$make_pid" || true
      exit 1
    fi
    sleep 0.05
  done
  shell_pid="$(cat "$ready_file")"
  kill -"$signal" "$shell_pid"
  : > "$release_file"
  wait "$make_pid" || status=$?

  if [ "$status" = 0 ]; then
    printf 'expected prepare-pg-worker to fail after SIG%s during binstall\n' \
      "$signal" >&2
    exit 1
  fi
  if ! grep -F -- "Error $expected_status" "$stderr_file" >/dev/null; then
    printf 'expected the recipe shell to exit %s after SIG%s, got:\n' \
      "$expected_status" "$signal" >&2
    cat "$stderr_file" >&2
    exit 1
  fi
  test ! -e "$output_path"
}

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

#!/usr/bin/env bash
# Contract tests for the `prepare-pg-worker` recipe in the Makefile.
#
# Exercises cache install and reuse, stale, tampered, missing and
# non-executable workers, custom `PG_WORKER_PATH` names, serialized concurrent
# preparations, signal interruption and failure paths against fake `cargo`,
# `jq` and `flock` binaries in a scratch directory. Invoked by
# `make test-prepare-pg-worker`.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

fake_bin="$scratch/bin"
workspace="$scratch/workspace"
log_file="$scratch/calls.log"
stderr_file="$scratch/stderr.log"

mkdir -p "$fake_bin" "$workspace"
: > "$log_file"

: "${PG_WORKER_TEST_JQ_OUTPUT=0.9.0}"
: "${PG_WORKER_TEST_JQ_FAIL=}"
: "${PG_WORKER_TEST_FAIL_FETCH=}"
: "${PG_WORKER_TEST_FAIL_BINSTALL=}"
: "${PG_WORKER_TEST_INSTALLED_VERSION=}"
: "${PG_WORKER_TEST_NO_WORKER=}"
: "${PG_WORKER_TEST_BUILD_TARGET=}"
: "${PG_WORKER_TEST_FLOCK_RENDEZVOUS=}"
: "${PG_WORKER_TEST_BINSTALL_RENDEZVOUS=}"
: "${PG_WORKER_TEST_BINSTALL_READY_FILE=}"
: "${PG_WORKER_TEST_BINSTALL_RELEASE_FILE=}"
real_flock="$(command -v flock || true)"
if [ -z "$real_flock" ]; then
  printf 'flock is required to test the worker release lock\n' >&2
  exit 1
fi
export PG_WORKER_TEST_JQ_OUTPUT PG_WORKER_TEST_JQ_FAIL PG_WORKER_TEST_FAIL_FETCH
export PG_WORKER_TEST_FAIL_BINSTALL PG_WORKER_TEST_INSTALLED_VERSION
export PG_WORKER_TEST_NO_WORKER PG_WORKER_TEST_BUILD_TARGET
export PG_WORKER_TEST_FLOCK_RENDEZVOUS PG_WORKER_TEST_BINSTALL_RENDEZVOUS
export PG_WORKER_TEST_BINSTALL_READY_FILE PG_WORKER_TEST_BINSTALL_RELEASE_FILE
export PG_WORKER_TEST_REAL_FLOCK="$real_flock"

cat > "$fake_bin/cargo" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail

printf 'cargo %s\n' "$*" >> "$PG_WORKER_TEST_LOG"

case "$1" in
  fetch)
    if [ "${PG_WORKER_TEST_FAIL_FETCH:-}" = "1" ]; then
      printf 'forced fetch failure\n' >&2
      exit 67
    fi
    ;;
  metadata)
    printf '{"packages":[{"name":"pgtestkit","version":"0.9.0"}]}\n'
    ;;
  binstall)
    install_path=
    package=
    while [ "$#" -gt 0 ]; do
      case "$1" in
        --install-path)
          shift
          install_path="$1"
          ;;
        --strategies)
          shift
          ;;
        --no-confirm)
          ;;
        *)
          package="$1"
          ;;
      esac
      shift
    done

    if [ -z "$install_path" ] || [ -z "$package" ]; then
      printf 'incomplete binstall invocation: install_path=%s package=%s\n' \
        "$install_path" "$package" >&2
      exit 65
    fi

    if [ "${PG_WORKER_TEST_FAIL_BINSTALL:-}" = "1" ]; then
      printf 'forced binstall failure\n' >&2
      exit 66
    fi

    package_version="${package#pgtestkit@=}"
    if [ "$package_version" = "$package" ]; then
      printf 'unexpected binstall package spec: %s\n' "$package" >&2
      exit 64
    fi
    installed_version="${PG_WORKER_TEST_INSTALLED_VERSION:-$package_version}"

    if [ -n "${PG_WORKER_TEST_BINSTALL_RENDEZVOUS:-}" ]; then
      attempts=0
      while [ ! -e "$PG_WORKER_TEST_BINSTALL_RENDEZVOUS/requested" ]; do
        attempts=$((attempts + 1))
        if [ "$attempts" -ge 400 ]; then
          printf 'timed out waiting for a second preparation to request the release lock\n' >&2
          exit 68
        fi
        sleep 0.05
      done
    fi

    if [ -n "${PG_WORKER_TEST_BINSTALL_READY_FILE:-}" ]; then
      printf '%s\n' "$PPID" > "$PG_WORKER_TEST_BINSTALL_READY_FILE"
    fi
    if [ -n "${PG_WORKER_TEST_BINSTALL_RELEASE_FILE:-}" ]; then
      attempts=0
      while [ ! -e "$PG_WORKER_TEST_BINSTALL_RELEASE_FILE" ]; do
        attempts=$((attempts + 1))
        if [ "$attempts" -ge 400 ]; then
          printf 'timed out waiting for the test to release binstall\n' >&2
          exit 69
        fi
        sleep 0.05
      done
    fi

    mkdir -p "$install_path"
    cat > "$install_path/pgtestkit" << SCRIPT
#!/usr/bin/env bash
set -euo pipefail
printf 'pgtestkit %s\n' '$installed_version'
SCRIPT
    chmod 0755 "$install_path/pgtestkit"

    if [ "${PG_WORKER_TEST_NO_WORKER:-}" != "1" ]; then
      printf 'fake pg_worker from pgtestkit %s\n' "$package_version" \
        > "$install_path/pg_worker"
      chmod 0755 "$install_path/pg_worker"
    fi
    ;;
  *)
    printf 'unexpected cargo invocation: %s\n' "$*" >&2
    exit 64
    ;;
esac
EOF

cat > "$fake_bin/jq" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail

cat >/dev/null
if [ "${PG_WORKER_TEST_JQ_FAIL:-}" = "1" ]; then
  exit 22
fi
printf '%s\n' "$PG_WORKER_TEST_JQ_OUTPUT"
EOF

cat > "$fake_bin/flock" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail

# The first caller claims ownership, takes the real lock and only then
# reports readiness. A later caller waits for that readiness, probes the same
# lock mode non-blockingly to prove the lock is actually contended, announces
# the request to the blocked installer and only then takes the real lock.
# Removing the lock or weakening it to a shared lock fails this rendezvous.
if [ -n "${PG_WORKER_TEST_FLOCK_RENDEZVOUS:-}" ]; then
  claimed="$PG_WORKER_TEST_FLOCK_RENDEZVOUS/claimed"
  ready="$PG_WORKER_TEST_FLOCK_RENDEZVOUS/ready"
  if ( set -o noclobber; printf '%s\n' "$$" > "$claimed" ) 2>/dev/null; then
    status=0
    "$PG_WORKER_TEST_REAL_FLOCK" "$@" || status=$?
    if [ "$status" -ne 0 ]; then
      exit "$status"
    fi
    : > "$ready"
    exit 0
  fi

  attempts=0
  while [ ! -e "$ready" ]; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 400 ]; then
      printf 'timed out waiting for the release-lock holder to become ready\n' >&2
      : > "$PG_WORKER_TEST_FLOCK_RENDEZVOUS/requested"
      exit 70
    fi
    sleep 0.05
  done

  shared=0
  for arg in "$@"; do
    case "$arg" in
      -s|--shared)
        shared=1
        ;;
    esac
  done
  lock_fd="${@: -1}"
  probe=(-n)
  if [ "$shared" -eq 1 ]; then
    probe+=(-s)
  fi
  probe+=("$lock_fd")
  if "$PG_WORKER_TEST_REAL_FLOCK" "${probe[@]}"; then
    : > "$PG_WORKER_TEST_FLOCK_RENDEZVOUS/requested"
    printf 'release lock probe did not contend; the lock is not exclusive\n' >&2
    exit 1
  fi
  : > "$PG_WORKER_TEST_FLOCK_RENDEZVOUS/requested"
fi
exec "$PG_WORKER_TEST_REAL_FLOCK" "$@"
EOF

chmod 0755 "$fake_bin/cargo" "$fake_bin/jq" "$fake_bin/flock"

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

write_stale_worker() {
  local output_path="$1"

  mkdir -p "$(dirname "$output_path")"
  printf 'stale pg_worker\n' > "$output_path"
  chmod 0755 "$output_path"
}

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
  if PG_WORKER_TEST_JQ_OUTPUT="" \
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

assert_default_install_uses_locked_version
assert_existing_matching_install_is_reused
assert_stale_worker_is_replaced_from_cached_archive
assert_non_executable_destination_is_restored
assert_tampered_archive_worker_is_reinstalled
assert_missing_archive_worker_triggers_reinstall
assert_mismatched_archive_is_replaced
assert_custom_worker_filename_is_installed
assert_concurrent_preparations_are_serialized
for signal_case in HUP:129 INT:130 TERM:143; do
  assert_signal_during_binstall_does_not_publish_worker \
    "${signal_case%%:*}" "${signal_case##*:}"
done
assert_fetch_target_and_failed_fetch
assert_empty_version_stops_before_binstall
assert_bad_jq_lookup_stops_before_binstall
assert_failed_binstall_stops
assert_post_install_version_mismatch_fails
assert_missing_worker_fails

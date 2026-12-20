#!/usr/bin/env bash
# Support fixtures for the `prepare-pg-worker` Makefile contract tests.
#
# Creates a scratch workspace and fake `cargo`, `jq`, `flock` and `sha256sum`
# executables, and provides shared make, log and archive helpers. Sourced by
# `prepare_pg_worker_makefile.sh`; not executed directly.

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

if [ -z "${PG_WORKER_TEST_METADATA_JSON:-}" ]; then
  PG_WORKER_TEST_METADATA_JSON='{"packages":[{"name":"pgtestkit","version":"0.9.0"}]}'
fi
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
: "${PG_WORKER_TEST_FAIL_SHA256SUM=}"
real_flock="$(command -v flock || true)"
if [ -z "$real_flock" ]; then
  printf 'flock is required to test the worker release lock\n' >&2
  exit 1
fi
real_jq="$(command -v jq || true)"
if [ -z "$real_jq" ]; then
  printf 'jq is required to evaluate the worker metadata lookup\n' >&2
  exit 1
fi
real_sha256sum="$(command -v sha256sum || true)"
if [ -z "$real_sha256sum" ]; then
  printf 'sha256sum is required to test the worker digest check\n' >&2
  exit 1
fi
export PG_WORKER_TEST_METADATA_JSON PG_WORKER_TEST_JQ_FAIL
export PG_WORKER_TEST_FAIL_FETCH PG_WORKER_TEST_FAIL_BINSTALL
export PG_WORKER_TEST_INSTALLED_VERSION PG_WORKER_TEST_NO_WORKER
export PG_WORKER_TEST_BUILD_TARGET PG_WORKER_TEST_FLOCK_RENDEZVOUS
export PG_WORKER_TEST_BINSTALL_RENDEZVOUS PG_WORKER_TEST_BINSTALL_READY_FILE
export PG_WORKER_TEST_BINSTALL_RELEASE_FILE PG_WORKER_TEST_FAIL_SHA256SUM
export PG_WORKER_TEST_REAL_FLOCK="$real_flock"
export PG_WORKER_TEST_REAL_JQ="$real_jq"
export PG_WORKER_TEST_REAL_SHA256SUM="$real_sha256sum"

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
    printf '%s\n' "$PG_WORKER_TEST_METADATA_JSON"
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

if [ "${PG_WORKER_TEST_JQ_FAIL:-}" = "1" ]; then
  exit 22
fi
exec "$PG_WORKER_TEST_REAL_JQ" "$@"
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

cat > "$fake_bin/sha256sum" << 'EOF'
#!/usr/bin/env bash
set -euo pipefail

if [ "${PG_WORKER_TEST_FAIL_SHA256SUM:-}" = "1" ]; then
  printf 'forced sha256sum failure\n' >&2
  exit 71
fi
exec "$PG_WORKER_TEST_REAL_SHA256SUM" "$@"
EOF

chmod 0755 "$fake_bin/cargo" "$fake_bin/jq" "$fake_bin/flock" \
  "$fake_bin/sha256sum"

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

#!/usr/bin/env bash
# Contract test for scripts/prepare_embedded_postgres.sh.
#
# The script runs the setup-only helper, restores the timezone aliases, and
# removes the scratch data directory. These cases prove the ordering, the
# scratch-directory isolation, and that a failure at each stage stops the
# script before the later stages run.

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
script="$repo_root/scripts/prepare_embedded_postgres.sh"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

log_file="$scratch/calls.log"
: > "$log_file"

# A fake Cargo that reports a manifest path without compiling anything.
cat > "$scratch/cargo" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
# A Cargo override may carry a toolchain selector before the subcommand. Log
# the whole invocation so the selector is visible to the assertions.
printf 'cargo %s\n' "$*" >> "$PG_SCRIPT_TEST_LOG"
while [ "$#" -gt 0 ] && [ "${1#+}" != "$1" ]; do shift; done
case "${1:-}" in
  metadata)
    printf '{"packages":[{"name":"pg-embed-setup-unpriv","manifest_path":"%s"}]}\n' \
      "$PG_SCRIPT_TEST_MANIFEST"
    exit 0
    ;;
  build) exit 0 ;;
  *) printf 'unexpected cargo invocation: %s\n' "$*" >&2; exit 64 ;;
esac
EOF

# A fake jq that returns the manifest path from the fake metadata.
cat > "$scratch/jq" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
cat >/dev/null
printf '%s\n' "$PG_SCRIPT_TEST_MANIFEST"
EOF

# A fake install that records the copy and places the binary.
cat > "$scratch/install" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [ "$1" = "-m" ]; then shift 2; fi
cp "$1" "$2"
chmod 0755 "$2"
printf 'install %s %s\n' "$1" "$2" >> "$PG_SCRIPT_TEST_LOG"
EOF

# A fake setup helper that records its environment and can be made to fail.
cat > "$scratch/setup" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'setup worker=%s runtime=%s data=%s version=%s tz=%s\n' \
  "$PG_EMBEDDED_WORKER" "$PG_RUNTIME_DIR" "$PG_DATA_DIR" "$PG_VERSION_REQ" "$TZ" \
  >> "$PG_SCRIPT_TEST_LOG"
mkdir -p "$PG_DATA_DIR"
if [ "${PG_SCRIPT_TEST_FAIL_SETUP:-}" = "1" ]; then
  printf 'forced setup failure\n' >&2
  exit 61
fi
EOF

# A fake alias script that records its argument and can be made to fail.
cat > "$scratch/aliases" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'aliases %s\n' "$1" >> "$PG_SCRIPT_TEST_LOG"
if [ "${PG_SCRIPT_TEST_FAIL_ALIASES:-}" = "1" ]; then
  printf 'forced alias failure\n' >&2
  exit 62
fi
EOF

chmod 0755 "$scratch/cargo" "$scratch/jq" "$scratch/install" \
  "$scratch/setup" "$scratch/aliases"

run_script() {
  local base_dir="$1"
  local cargo_override="${PG_SCRIPT_TEST_CARGO:-$scratch/cargo}"
  shift
  PATH="$scratch:$PATH" \
    PG_SCRIPT_TEST_LOG="$log_file" \
    PG_SCRIPT_TEST_MANIFEST="$scratch/pg-embed/Cargo.toml" \
    "$@" bash "$script" \
    --base "$base_dir" \
    --cargo "$cargo_override" \
    --runtime-dir "$base_dir/runtime" \
    --setup-path "$scratch/installed-setup" \
    --worker-path "$scratch/worker" \
    --aliases-script "$scratch/aliases" \
    --target-dir "$scratch" >/dev/null
}

assert_log_contains() {
  local expected="$1"
  if ! grep -F -- "$expected" "$log_file" >/dev/null; then
    printf 'expected log to contain: %s\n' "$expected" >&2
    cat "$log_file" >&2
    exit 1
  fi
}

readonly base="$scratch/base"

# Happy path: the helper runs first with the scratch data directory, then the
# aliases are restored, then the scratch directory is removed.
: > "$log_file"
mkdir -p "$base" "$scratch/pg-embed" "$scratch/build"
mkdir -p "$scratch/debug"; cp "$scratch/setup" "$scratch/debug/pg_embedded_setup_unpriv"
run_script "$base" env
assert_log_contains "setup worker=$scratch/worker runtime=$base/runtime data=$base/setup-data version==18.6.1 tz=UCT"
assert_log_contains "aliases $base/runtime"
test ! -e "$base/setup-data" || {
  printf 'scratch data directory should be removed\n' >&2
  exit 1
}

# A setup failure stops before the aliases run and leaves the scratch data in
# place for diagnosis.
: > "$log_file"
rm -rf "$base"
mkdir -p "$base" "$scratch/build"
mkdir -p "$scratch/debug"; cp "$scratch/setup" "$scratch/debug/pg_embedded_setup_unpriv"
if run_script "$base" env PG_SCRIPT_TEST_FAIL_SETUP=1 2>/dev/null; then
  printf 'expected the script to fail when setup fails\n' >&2
  exit 1
fi
assert_log_contains 'setup worker='
if grep -F 'aliases ' "$log_file" >/dev/null; then
  printf 'aliases must not run after a setup failure\n' >&2
  exit 1
fi
test -d "$base/setup-data" || {
  printf 'scratch data from a failed setup should remain\n' >&2
  exit 1
}

# An alias failure is reported and the scratch directory is not removed.
: > "$log_file"
rm -rf "$base"
mkdir -p "$base" "$scratch/build"
mkdir -p "$scratch/debug"; cp "$scratch/setup" "$scratch/debug/pg_embedded_setup_unpriv"
if run_script "$base" env PG_SCRIPT_TEST_FAIL_ALIASES=1 2>/dev/null; then
  printf 'expected the script to fail when the alias restore fails\n' >&2
  exit 1
fi
assert_log_contains "aliases $base/runtime"
test -d "$base/setup-data" || {
  printf 'scratch data should remain after an alias failure\n' >&2
  exit 1
}

# A Cargo override with a toolchain selector must reach the build intact.
: > "$log_file"
rm -rf "$base"
mkdir -p "$base" "$scratch/debug"
cp "$scratch/setup" "$scratch/debug/pg_embedded_setup_unpriv"
PG_SCRIPT_TEST_CARGO="$scratch/cargo +stable" run_script "$base" env
assert_log_contains 'cargo +stable build --locked --manifest-path'

# A Cargo executable whose path contains spaces must stay one argument.
spaced_dir="$scratch/pg tools"
mkdir -p "$spaced_dir"
cp "$scratch/cargo" "$spaced_dir/cargo"
: > "$log_file"
rm -rf "$base"
mkdir -p "$base" "$scratch/debug"
cp "$scratch/setup" "$scratch/debug/pg_embedded_setup_unpriv"
PG_SCRIPT_TEST_CARGO="$spaced_dir/cargo" run_script "$base" env
assert_log_contains "cargo build --locked --manifest-path"
if grep -F 'incomplete' "$log_file" >/dev/null; then
  printf 'the spaced path must not be split\n' >&2
  exit 1
fi

printf 'prepare_embedded_postgres.sh contract: ok\n'

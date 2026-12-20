#!/usr/bin/env bash
# Contract tests for the `prepare-pg-worker` recipe in the Makefile.
#
# Exercises cache install and reuse, stale, tampered, missing and
# non-executable workers, custom `PG_WORKER_PATH` names, serialized concurrent
# preparations, signal interruption and failure paths against fake `cargo`,
# `jq`, `flock` and `sha256sum` binaries in a scratch directory. Fixtures,
# assertions, fake tools and cases live in sibling sourced files so each file
# stays within the repository line limit.
# Invoked by `make test-prepare-pg-worker`.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=tests/prepare_pg_worker_makefile_support.sh
source "$script_dir/prepare_pg_worker_makefile_support.sh"
# shellcheck source=tests/prepare_pg_worker_makefile_doubles.sh
source "$script_dir/prepare_pg_worker_makefile_doubles.sh"
# shellcheck source=tests/prepare_pg_worker_makefile_cases.sh
source "$script_dir/prepare_pg_worker_makefile_cases.sh"
# shellcheck source=tests/prepare_pg_worker_makefile_failure_cases.sh
source "$script_dir/prepare_pg_worker_makefile_failure_cases.sh"

assert_default_install_uses_locked_version
assert_cargo_selector_reaches_metadata_and_binstall
assert_cargo_path_with_spaces_stays_one_argument
assert_multiple_root_versions_stop_before_binstall
assert_fixture_lockfile_mismatch_stops_before_fixture_run
assert_fixture_lockfile_multiple_versions_stop_before_fixture_run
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
assert_flock_failure_stops_before_binstall
assert_existing_worker_checksum_failure_stops_before_reinstall
assert_installed_worker_checksum_failure_stops_before_stamp
assert_post_install_version_mismatch_fails
assert_missing_worker_fails

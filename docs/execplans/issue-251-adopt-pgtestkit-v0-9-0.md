# Adopt pgtestkit v0.9.0 as the embedded PostgreSQL test harness

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & Discoveries`, `Decision Log`,
and `Outcomes & Retrospective` are updated as work proceeds.

Status: IMPLEMENTED

## Purpose / big picture

`pgtestkit` is the new name of `pg-embed-setup-unpriv`. Version 0.9.0 is the
first release published under the new package, crate path and setup binary name
while keeping the `pg_worker` helper, every `PG_*` environment variable,
`.pg.toml`, and the cache and data directory layouts unchanged. At the start of
this work the repository depended on `pg-embed-setup-unpriv` 0.6.3, so the
adoption crossed the 0.7.0, 0.8.0 and 0.9.0 migrations.

The observable outcome is that `Cargo.toml` depends on `pgtestkit = "0.9.0"`
with the `diesel-support` feature, `tests/postgres_recursive.rs` uses the
documented `pgtestkit::fixtures` and root re-exports, `make prepare-pg-worker`
installs the matching `pg_worker` from the locked `pgtestkit` release archive
and verifies its version, and a pull-request Continuous Integration (CI) lane
runs the PostgreSQL tests outside `cfg(coverage)` and records their count. The
library's public API and its Rust 1.86 minimum supported Rust version (MSRV)
check remain unchanged. Upstream guides are vendored at the release tag, the
assessment and postmortem are recorded in `docs/`, and superseded workarounds
are removed where `pgtestkit` 0.9.0 makes them unnecessary.

## Constraints

- Follow `AGENTS.md`; use `rust-router` and the smallest relevant follow-on
  skill for Rust work, and `python-router` for Python contract-test edits.
- Keep `pgtestkit` a dev-dependency only. The library's `rust-version = "1.86"`
  and the library-only `cargo +1.86 check --lib --locked --all-features` must
  continue to pass.
- Preserve SQLite and PostgreSQL backend and `async` feature independence. Do
  not include the feature-selection redesign from issue #204 in this change.
- Preserve per-test database isolation through template-cloned
  `TemporaryDatabase` values on the shared cluster handle.
- Preserve idempotent reruns and the prohibition on process-environment
  mutation (`clippy.toml` bans `set_var`/`remove_var`).
- Do not edit generated vendored upstream guides by hand. Record provenance in
  a repository-owned document.
- Do not adopt the old-name `pg-embed-setup-unpriv` 0.9.0 package, and do not
  use an unreleased checkout in place of the published crate.
- Keep ADR 0001 and completed ExecPlans as historical records.
- Run formatting, format checks, lint and tests sequentially for this
  worktree, logging bulky output under `/tmp`. Do not run concurrent Cargo
  gates in the same worktree.
- If a capability is missing, record the gap and consequences rather than
  adding hidden-API dependencies or weakening behaviour.

## Tolerances (exception triggers)

- Public API: any required change to `src/` public items stops the work for
  review.
- MSRV: if `cargo +1.86 check --lib --locked --all-features` fails solely due to
  the new dev-dependency, stop and record the blocker rather than raising
  `rust-version`.
- PostgreSQL tests: if the migrated PostgreSQL tests fail for the same reason
  after three corrective attempts, stop and document the evidence.
- Unresolved upstream blocker: partial migration is not presented as complete.
- Build time: a commit gate that compiles Rust may queue behind other agents
  through compile admission; wait rather than cancelling or retrying.

## Risks

- Risk: `pgtestkit` 0.9.0 requires Rust 1.94 and pulls `ortho_config` 0.12 and
  `postgresql_embedded` 0.22, which may affect the lockfile or the Rust 1.86
  library-only check. Mitigation: pin explicitly, regenerate the lockfile, and
  run the MSRV check early.
- Risk: `pg_worker` is now required for every lifecycle, including
  unprivileged test runs. Mitigation: provision it in `make test`, document
  direct invocations, and update the mutation workflow to install it.
- Risk: the prior unique `PG_RUNTIME_DIR`/`PG_DATA_DIR` run base and the
  `PG_PASSWORD` workflow pin were workarounds for older sharing behaviour.
  Mitigation: test repeated runs on 0.9.0 before removing them; keep an
  explicit justification for any mechanism retained.
- Risk: `coverage` builds compile the PostgreSQL tests to zero tests.
  Mitigation: add a pull-request lane that executes them and records the
  observed count.
- Risk: the vendoring helper formats Markdown and may need deterministic output.
  Mitigation: rerun the helper and verify the files are unchanged.

## Progress

- [x] (2026-12-17) Renamed the branch, set the Lody title and linked the session
  on issue #251.
- [x] (2026-12-17) Verified prerequisites: crates.io `pgtestkit` 0.9.0 checksum
  `be1bf85a822b7a7798c052977ab1936f4a7c945784401cb2a168e02ef46bd5b0`,
  `rust-version = "1.94"`, upstream tag `v0.9.0` resolves to commit
  `30f421f5ffa9647fd730bff33cf708223d4b7815`, and the release archive contains
  `pgtestkit` and `pg_worker`.
- [x] (2026-12-17) Vendored `docs/users-guide.md` and
  `docs/v0-9-0-migration-guide.md` from the verified tag into
  `docs/pgtestkit-users-guide.md` and
  `docs/pgtestkit-v0-9-0-migration-guide.md` using `agent-helper-scripts`
  revision `170c087825e98aae753c671ecee79a262264aa64`.
- [x] (2026-12-17) Surveyed the baseline harness at `ff84d79` and wrote
  `docs/pgtestkit-adoption-assessment.md`; measured the baseline source build of
  `pg_worker` through `make prepare-pg-worker` (2178.291 s wall in the shared
  compile queue, `/tmp/bench-baseline-prepare-pg-worker.out`).
- [x] (2026-12-17) Recorded baseline PostgreSQL test runs at `ff84d79` with
  `pg-embed-setup-unpriv` 0.6.3 and PostgreSQL 18.6.0: cold single-test 18.995
  s wall (includes binary download/extraction), warm single-test 1.180 s, full
  suite parallel 2.548/2.348/2.467 s (9 passed), serial 3.116/3.232 s, fresh
  root with warm cache 2.562 s, cold cache full suite 8.102 s, concurrent
  processes sharing one root 2.681/2.750 s. Logs: `/tmp/bench-baseline-*.out`.
  Reproduced guide vendoring: rerunning the helper into `/tmp/vendor-repro-251`
  yields byte-identical files (`diff` exit 0).
- [x] (2026-12-17) Migrated the dependency to `pgtestkit = "0.9.0"`, updated
  `tests/postgres_recursive.rs` imports to `pgtestkit::fixtures`, and added
  sync and async UTC timezone connection tests.
- [x] (2026-12-17) Replaced the source `prepare-pg-worker` recipe with a
  version-checked `cargo binstall` release install, rewrote
  `tests/prepare_pg_worker_makefile.sh`, added the `test-postgres` Makefile
  target, and added the pull-request `postgres-tests` CI job and its contract
  test.
- [x] (2026-12-17) Ran and recorded the migrated tests: `make test-postgres`
  11 passed from cold (22.206 s) and warm (6.089 s / 4.526 s) caches; repeated
  runs and two concurrent processes sharing `PG_EMBED_ROOT` passed; missing and
  invalid worker fail with `WorkerBinaryMissing`; simulated version drift is
  replaced by `make prepare-pg-worker` (4.431 s). Logs:
  `/tmp/after-make-test-postgres-*.out`, `/tmp/bench-after*.out`,
  `/tmp/after-no-worker.out`, `/tmp/after-bad-worker.out`,
  `/tmp/after-prepare-pg-worker-*.out`.
- [x] (2026-12-17) Strengthened the UTC tests to query `SHOW TIME ZONE`
  immediately after Diesel's `establish` (sync and async), proving Diesel's own
  `SET TIME ZONE 'UTC'` ran; `make test-postgres` re-ran and passed 11 tests in
  12.82 s (`/tmp/test-postgres-251-final.out`).
- [x] (2026-12-17) Passed `make fmt`, `make check-fmt`, `make markdownlint`,
  `make nixie`, `make test-prepare-pg-worker`, and the workflow contract tests
  for the edited files. A `make test` run was stopped by the harness background
  time limit while `prepare-nested-builds` waited in the shared compile
  admission queue after two hours; no test failed and the PostgreSQL tests were
  re-run directly through `make test-postgres`.
- [x] (2026-12-18) Passed `make lint` (interrogate 100%, yamllint, actionlint,
  `cargo doc`, clippy with `-D warnings`, Whitaker; `/tmp/lint-251-rerun.out`)
  and `RUSTFLAGS="" cargo +1.86 check --lib --locked --all-features`
  (`/tmp/msrv-251.out`).
- [x] (2026-12-18) Passed `make test` (`/tmp/make-test-251-final.out`): unit
  tests 29 passed, `build_standard_contract` 91 passed, `postgres_recursive` 11
  passed in 2.83 s, `search_sql_properties` 1 passed, `sqlite_recursive` 4
  passed, `sqlite_statement_cache` 4 passed, trybuild 2 passed (and 2 in the
  warm-up), examples 3 passed. Passed `make typecheck`
  (`/tmp/typecheck-251.out`). `make test-workflow-contracts`: 38 passed, 1
  failed — the pre-existing
  `build_footprint_test.py::
  test_the_documented_incremental_override_turns_incremental_back_on`,
  which fails on this host because the host-wide `build-limits-rustc` wrapper
  refuses `CARGO_INCREMENTAL=1` (`/tmp/test-workflow-contracts-251.out`); the
  edited contract tests pass directly (`11 passed`).
- [x] (2026-12-18) Addressed the initial CodeRabbit review findings (grammar,
  baseline tense, postmortem spelling in `dd39283`, `test-postgres`
  recipe-scoped Makefile assertions) and replaced the Ubuntu 26.04
  mutation-runner assumption with container evidence: 18.6.1 and 19.0.0
  archives bundle `libxml2.so.2` and pass preflight and server start on
  `ubuntu:26.04`, while 17.11.0 fails; retained `ubuntu-24.04` on the
  `postgres-tests` lane as the upstream-verified image. The ADR 0001 amendment
  added at that point was later reverted to keep the historical record
  unchanged; adoption details remain in ADR 0005.
- [x] (2026-12-18) Observed GitHub Actions run `50209873509` on `93157b1`:
  `postgres-tests` passed 11 tests in 15.91 s on `ubuntu-24.04` and the MSRV
  job passed; `build-test` failed on postmortem spelling, fixed in `dd39283`.
- [x] (2026-12-18) Run `50218666225` on `79332cc` failed all 11 PostgreSQL
  tests with HTTP 403 from `api.github.com` for the theseus-rs release lookup;
  `17664a3` passes `GITHUB_TOKEN: ${{ github.token }}` to the test step and
  pins it in the lane contract test. Run `50219721702` on `17664a3` passed
  `postgres-tests` (11 tests, 17.70 s) and the MSRV job.
- [x] (2026-12-18) Completed the assessment, postmortem, ADR and vendored-guide
  updates; passed the local gates and GitHub Actions run `50220797227` on
  `3188506` (all jobs), following run `50219721702` on `17664a3` (including
  `postgres-tests` and `msrv`). Delivery (readiness, CodeRabbit review and
  merge) is tracked on PR #252.
- [x] (2026-12-18) Addressed the original-issue assessment findings: cached
  release binaries under `target/pgtestkit-<version>` with a worker digest
  stamp, content-bound destination installation, custom `PG_WORKER_PATH`
  support and the expanded shell tests; restored historical ADR 0001; committed
  raw benchmark records in `docs/benchmarks/pgtestkit-v0-9-0-adoption-raw.csv`
  and the fresh-cache test log; and made the UTC connection tests
  discriminating by setting the temporary database default timezone to
  `America/New_York`. Re-measured `make prepare-pg-worker` at 3.826 s cold,
  0.537 s reuse and 0.530 s stale replacement; `make test-postgres` passed 11
  tests in 2.41 s and `make test` passed all targets with 11 PostgreSQL tests
  in 2.49 s. `make lint`, `make typecheck`, `make check-fmt`,
  `make markdownlint`, `make nixie`, `make test-prepare-pg-worker` and the Rust
  1.86 library MSRV check passed; the workflow contract suite again had the
  pre-existing host `build_footprint_test` failure (38 passed, 1 failed).
  Clarified the verification milestone to name the real async Diesel tests and
  timezone-data extraction checks instead of undefined synthetic/timezone-alias
  items, and fixed the review finding that an identical non-executable
  destination worker was not being restored.
- [x] (2026-12-18) GitHub Actions run `50232807642` on commit `b4cf302` passed
  all jobs: `postgres-tests` (11 tests, 19.96 s), `msrv`, and `build-test`
  including coverage and workflow contracts. The local `make test` after the
  non-executable destination fix passed all targets with 11 PostgreSQL tests in
  3.12 s, and the CodeRabbit CLI review reported zero findings.
- [x] (2026-12-18) Addressed the original-issue reassessment finding:
  `prepare-pg-worker` now serializes release-cache preparation with an exclusive
  `flock` on `target/.pgtestkit-<version>.lock`, writes the install stamp via
  rename, and installs the destination worker atomically via a temporary file
  and rename. `tests/prepare_pg_worker_makefile.sh` adds a coordinated
  two-process concurrency case and confirms one `cargo binstall` for the shared
  cold cache. `make test-prepare-pg-worker`, `make check-fmt`,
  `make markdownlint`, `make lint`, `make typecheck` and `make test` (11
  PostgreSQL tests in 3.10 s) passed after the change. GitHub Actions run
  `50241449232` on commit `1ed3432` passed all jobs: `postgres-tests` (11
  tests, 19.71 s), `msrv`, and `build-test` including coverage and workflow
  contracts.
- [x] (2026-12-18) Addressed the final review findings: the `prepare-pg-worker`
  recipe keeps temporary-file cleanup on `EXIT` and exits non-zero on `HUP`,
  `INT` and `TERM`, so a signal during `cargo binstall` stops before
  verification or publication. The concurrency shell test now holds the first
  installation at a deterministic rendezvous until the second preparation waits
  for the lock holder, confirms contention with a non-blocking probe of the
  same lock mode, and requests the release lock (all bounded), so removing the
  lock or weakening it to a shared lock fails the test without relying on a
  sleep. Cases send `SIGTERM`, `SIGHUP` and `SIGINT` to the recipe shell during
  `binstall`, assert the recipe exits with the handler status (143, 129 or 130)
  and does not publish the worker, rejecting removal of any trap, the
  non-exiting trap, lock removal and a shared lock. The shell script carries a
  module-level header and `tests/postgres_recursive.rs` states the `pgtestkit`
  shared-cluster and template-clone contract. `make test-prepare-pg-worker`,
  `shellcheck`, `mbake validate Makefile`, the documentation and Rust gates,
  GitHub Actions run `50247601042` on commit `809361a` (`postgres-tests` 11
  tests in 17.96 s, `msrv`, `build-test`), run `50251386885` on `17f4db9`
  (`postgres-tests` 11 tests in 18.44 s, `msrv`, `build-test`) and run
  `50266145102` on `6efb5aa` (`postgres-tests` 11 tests in 20.87 s, `msrv`,
  `build-test`) passed.
- [x] (2026-12-18) Addressed the formal review and Codex findings: ADR 0005's
  status carries its acceptance date and summary; the ExecPlan uses past tense
  for the previous dependency, refreshes the lockfile after the manifest change
  and limits warm-time comparison to the same PostgreSQL version; the
  postmortem matches that qualification; the assessment records the external
  `agent-helper-scripts` vendoring script path, revision and invocation while
  the vendored guides remain verbatim; `docs/users-guide.md` carries the
  repository-owned Ubuntu 26.04 qualification. The worker contract tests were
  split into an entry script with sourced support and case files (37, 282 and
  333 lines), each within the 400-line limit, with `shellcheck -x` passing on
  the entry script. Local gates passed and GitHub Actions run `50274005545` on
  commit `2636da6` passed all jobs (`postgres-tests` 11 tests, `msrv`,
  `build-test`); the split repair was revalidated before its follow-up push.
- [x] (2026-12-18) Merged `origin/main` (`1f094d6`, PR #249 feature-isolation
  gate) into the adoption branch. Resolved `.github/workflows/ci.yml` and
  `Makefile` conflicts so both the `postgres-tests` lane and the
  `feature-isolation` job remain, migrated the `postgres-sync` and
  `postgres-async` fixtures from `pg-embed-setup-unpriv` 0.6.3 to `pgtestkit`
  0.9.0 with `pgtestkit::fixtures::shared_cluster_handle`, unified
  `prepare-feature-isolation`/`test-feature-isolation` on
  `PG_WORKER_PATH`/`PG_EMBED_ROOT`, removed the superseded
  `prepare-embedded-postgres` helper and timezone-alias workaround (with their
  tests), renumbered the adoption ADR to 0005, and updated the developer guide,
  assessment, postmortem and changelog to cover the merged scope.
- [x] (2026-12-18) Addressed the final assessment recommendations: added an
  `[Unreleased]` changelog entry for the harness adoption, `PG_EMBED_ROOT` and
  worker changes, and clarified that the mutation workflow stopped pinning
  `PG_PASSWORD` while `pgtestkit` still supports that environment variable.
  Added a bounded `proptest` over eight representative non-UTC IANA defaults
  that verifies the recorded database default before checking both sync and
  async Diesel connections report `UTC`; the fixed-zone regression anchors
  remain. Split the recursive search and timezone tests into
  `tests/postgres_recursive_support/search.rs` (254 lines) and
  `tests/postgres_recursive_support/timezone.rs` (148 lines), leaving
  `tests/postgres_recursive.rs` at 262 lines, and updated the expected suite
  count to twelve. GitHub Actions run `50276127102` on `69399c4` passed all jobs
  (`postgres-tests` 11 tests in 19.75 s, `msrv`, `build-test`); the follow-up
  head is revalidated before push.
- [x] (2026-12-19) Revalidated the merged tree before push: `make lint`
  (interrogate 100%, yamllint, actionlint, `cargo doc`, Clippy with
  `-D warnings`, Whitaker) and `make typecheck` passed; `make test-postgres`
  passed all 12 PostgreSQL tests in 34.86 s from a fresh PostgreSQL 19.0.0
  cache; `make test` passed all targets (12 PostgreSQL tests in 4.62 s, 29 unit
  tests, 91 build-standard contract tests, 1 search property test, 4
  `sqlite_recursive` tests, 4 `sqlite_statement_cache` tests, 2 trybuild tests
  and 3 example tests); `make test-feature-isolation` passed 16 harness tests
  including the ignored matrix test that exercises the migrated `postgres-sync`
  and `postgres-async` fixtures against `pgtestkit`;
  `RUSTFLAGS="" cargo +1.86 check --lib --locked --all-features` passed; and
  `make check-fmt` and `make markdownlint` passed. Logs:
  `/tmp/lint-issue-251-adopt-pgtestkit-v0-9-0.out`,
  `/tmp/typecheck-issue-251-adopt-pgtestkit-v0-9-0.out`,
  `/tmp/test-postgres-issue-251-adopt-pgtestkit-v0-9-0.out`,
  `/tmp/test-issue-251-adopt-pgtestkit-v0-9-0.out`,
  `/tmp/test-feature-isolation-issue-251-adopt-pgtestkit-v0-9-0.out` and
  `/tmp/msrv-issue-251-adopt-pgtestkit-v0-9-0.out`. Earlier
  `test-feature-isolation` attempts were stopped by the harness background time
  limit while waiting in the compile admission queue; the rerun against the
  warmed fixture workspace passed.
- [x] (2026-12-19) Addressed the merged-head assessment finding that
  `prepare-pg-worker` resolved only the root lockfile while the
  feature-isolation fixtures use a separate lockfile: the recipe now extracts
  `pgtestkit` from both `Cargo.lock` files and fails before locking, installing
  or publishing when the fixture lockfile is missing the version or resolves a
  different one. `tests/prepare_pg_worker_makefile_cases.sh` changes the
  fixture lockfile to 0.8.0 and confirms `prepare-feature-isolation` stops
  before any `cargo binstall` or fixture run, and the worker contract suite plus
  `make prepare-pg-worker` passed.
- [x] (2026-12-19) Addressed the merged-head reassessment finding that
  `prepare-pg-worker` read only the first `pgtestkit` entry in the fixture
  lockfile: the recipe now collects every `pgtestkit` version from
  `tests/feature_isolation/Cargo.lock` and rejects missing, multiple or
  mismatching versions before locking, installing or publishing. A contract
  case with both 0.9.0 and 0.8.0 confirms `prepare-feature-isolation` stops
  before any `cargo binstall` or fixture run. ADR 0005 now links ADR 0001 and
  records the retired arrangements, and the developer and users' guides list
  `flock` and `cargo-binstall` prerequisites. The local CodeRabbit CLI review
  also flagged the fixed-list timezone `proptest` as random sampling; it is
  replaced by a deterministic `rstest` table over all eight defaults, the fixed
  anchors use `#[rstest]`, and the PostgreSQL test count rises to nineteen.
- [x] (2026-12-19) Addressed the final reassessment finding that
  `prepare-pg-worker` and the mutation workflow selected the first `pgtestkit`
  entry without proving there is only one: the recipe now requires a single root
  `pgtestkit` version from `cargo metadata --locked`, rejects missing or
  multiple root versions, and the mutation workflow rejects missing or multiple
  `Cargo.lock` entries before installing the worker. The fake `jq` in the
  worker contract tests now evaluates the real query against configurable
  metadata JSON, a new contract case supplies two root versions, and the
  workflow contract test pins the new `setup-commands` text.
- [x] (2026-12-19) Addressed the `d80ac87` assessments and the fresh local
  CodeRabbit CLI findings. The postmortem heading is now "Not established as
  library overhead", the ExecPlan cold-time conclusion preserves uncertainty,
  and the fixture import note records that the documented `pgtestkit::fixtures`
  path was adopted while `test_support::shared_cluster_handle` remains
  available. `prepare-pg-worker` is split into separate query and installation
  units (`scripts/resolve_pgtestkit_version.sh` and
  `scripts/prepare_pg_worker.sh`) so the recipe is orchestration only; checksum
  failures now stop before reinstall or stamp publication, the mismatched
  archive case seeds a matching install stamp, and the mutation workflow's
  `setup-commands` snippet has an executable contract test for success,
  missing, multiple and mismatched versions. The PostgreSQL lane contract
  rejects non-executing invocation strings. The mutation workflow's missing
  `GITHUB_TOKEN` on caller setup and test steps remains the documented
  shared-actions issue #776 blocker because the pinned reusable workflow takes
  no secret input and runs those steps itself.
- [x] (2026-12-20) Restored the `CARGO` command override contract in the new
  worker scripts after the `413d63b` assessment found that
  `CARGO='cargo +stable'` was being executed as one executable name. Both
  `scripts/resolve_pgtestkit_version.sh` and `scripts/prepare_pg_worker.sh` now
  keep an existing executable path as one argument (preserving spaces) and
  split other values into a command and arguments, matching the removed setup
  helper. The `fetch-locked` prerequisite also keeps an existing spaced
  executable path intact, and the spaced-path contract case now runs through
  `make prepare-pg-worker`. Contract cases verify the selector reaches
  `cargo metadata` and `cargo binstall`. The worker test fakes moved into
  `tests/prepare_pg_worker_makefile_doubles.sh`, leaving fixtures and
  assertions in `_support.sh`; a forced `flock` failure case verifies a
  non-zero exit, the release-lock diagnostic and no install or publication. The
  mutation workflow's separate single-version check and ephemeral PATH install
  are documented in the workflow, ADR 0005, the assessment and the developers'
  guide, including how those guarantees differ from `make prepare-pg-worker`.
- [x] (2026-12-20) Completed verification on `9792c84`. CI run `50567455182`
  passed all jobs (`postgres-tests` 19 tests, `feature-isolation` 16 tests,
  `build-test` including 50 workflow-contract tests, `msrv`). Local `make test`
  passed all targets with 19 PostgreSQL tests in 4.10 s, 29 unit tests, 91
  build-standard contract tests, 1 search property test, 4 `sqlite_recursive`
  tests, 4 `sqlite_statement_cache` tests, 2 trybuild tests and 3 example
  tests. A manual `workflow_dispatch` of `mutation-testing.yml` (run
  `50568668053`, GitHub-hosted Ubuntu 26.04.1 LTS, runner image `ubuntu-26.04`)
  succeeded across detect, all six mutant shards and summarize: the setup
  commands installed `pgtestkit` 0.9.0 and `pg_worker` into
  `/home/runner/.cargo/bin`, every shard's unmutated baseline passed including
  all 19 PostgreSQL tests (15.00 s in shard 3), and cargo-mutants reported 55
  mutants across the shards (9 caught, 46 unviable, 0 missed or timed out). The
  missing `GITHUB_TOKEN` on caller setup and test steps (#776) did not cause a
  rate-limit failure in this run; the risk remains upstream.

## Surprises & discoveries

- Observation: `pg_worker` 0.9.0 accepts only `setup`, `start`, `stop`,
  `cleanup` and `cleanup-full` plus a config path; it has no `--version` or
  `--help` flag. Evidence: running the release binary with `--version` returns
  `InvalidArgs("unknown operation '--version'")`. Impact: alignment is checked
  through the sibling `pgtestkit --version` binary shipped in the same release
  archive; a direct worker version query is an upstream recommendation.

- Observation: `cargo binstall pgtestkit@0.9.0` installs both `pgtestkit` and
  `pg_worker` from the GitHub release archive in about 2.2 seconds on this
  host. Evidence: `/tmp/pgtestkit-binstall-test.out`. Impact: the source build
  in `prepare-pg-worker` can be retired.

- Observation: vendored guide diffs contain only the generated provenance note,
  reflowed prose and revision-pinned absolute URLs to upstream files not
  imported here. Evidence: `diff -u` against the verified checkout. Impact: the
  vendoring is faithful to the tagged commit.

- Observation: `cargo update` on 2026-12-17 resolved `smallvec 2.0.0-rc.2`
  through `serde-saphyr 0.0.6` (`serde-saphyr` requires
  `smallvec = "2.0.0-alpha.11"`), and that pre-release declares
  `rust-version = "1.100"`, above the pinned 1.99.1 toolchain and the
  `pgtestkit` 0.9.0 declared Rust 1.94 floor. Upstream's own lockfile pins
  `smallvec 2.0.0-beta.3`; this repository pinned `smallvec 2.0.0-beta.4`
  (`rust-version = "1.86"`) with
  `cargo update -p smallvec@2.0.0-rc.2 --precise 2.0.0-beta.4`. Evidence:
  `cargo metadata --locked` and `cargo info smallvec@2.0.0-rc.2`. Impact: a
  fresh dependency resolution needs that pin; recorded as an upstream finding.

- Observation: the 0.6.3-era unique run-base workaround (`PG_EMBED_RUN_ID`,
  `PG_EMBED_BASE`, explicit `PG_RUNTIME_DIR`/`PG_DATA_DIR`, sticky mode) is
  superseded by the documented `PG_EMBED_ROOT` derived-root layout: 0.9.0
  claims per-cluster data slots, maintains per-slot password files, sweeps dead
  slots, and isolates concurrent test processes. Evidence: upstream
  `docs/users-guide.md` "Per-cluster data directories" and
  `src/bootstrap/prepare/{layout,cluster_slot}`. Impact: the Makefile and
  documentation now use `PG_EMBED_ROOT=target/pg-embed`; repeated and
  concurrent runs verify it.

- Observation: PostgreSQL 18.6.1 and 19.0.0 archives bundle `libxml2.so.2` and
  `libgssapi_krb5.so.2` with RUNPATH `$ORIGIN:$ORIGIN/../lib`, and in a bare
  `ubuntu:26.04` container both pass `pgtestkit` setup; 19.0.0 also starts as
  `nobody` and returns PostgreSQL 19.0/`UTC`. The 17.11.0 archive does not
  bundle those libraries and fails the runtime preflight on Ubuntu 26.04.
  Evidence: rootless Podman checks on 2026-12-18. Impact: the upstream guide's
  Ubuntu 26.04 gap is archive-version specific; the default latest (19.0.0)
  works there, though the CI PostgreSQL lane remains on the upstream-verified
  `ubuntu-24.04` image.

## Decision Log

- Decision: Execute the plan immediately without a separate approval pause.
  Rationale: the task explicitly authorizes implementation, verification, push,
  draft PR creation and merge, and the repository's `AGENTS.md` requires
  keeping the ExecPlan current during execution. Date/Author: 2026-12-17,
  implementation agent.

- Decision: Use `pgtestkit::fixtures::shared_cluster_handle` and keep the
  shared-cluster plus template-clone architecture. Rationale: ADR 0001 records
  that architecture, the 0.9.0 migration guide names `fixtures` as the
  documented home, and no removed API is used by this repository. Date/Author:
  2026-12-17, implementation agent.

- Decision: Provision `pg_worker` from the release archive with `cargo binstall`
  into a versioned `target/pgtestkit-<version>` cache under an exclusive
  `flock`, verify the installed archive's `pgtestkit --version` against the
  locked `pgtestkit` version, stamp the archive worker digest, and atomically
  install the archive worker to `PG_WORKER_PATH` when the destination differs.
  Rationale: the issue prefers the release archive and asks for a version check
  rather than convention; `pg_worker` exposes no version flag at 0.9.0, binding
  reuse to the digest and destination contents prevents a stale worker from
  passing the check, and serialization with atomic replacement prevents
  concurrent preparations from deleting or exposing partial installations.
  Date/Author: 2026-12-18, implementation agent.

- Decision: Replace the unique per-invocation `PG_RUNTIME_DIR`/`PG_DATA_DIR`
  run base with `PG_EMBED_ROOT=target/pg-embed`. Rationale: 0.9.0's derived
  root supplies per-cluster data slots, per-slot password files, dead-slot
  sweeping and concurrency isolation, retiring the 0.6.3 workaround rather than
  retaining it. Date/Author: 2026-12-17, implementation agent.

- Decision: Keep the pull-request PostgreSQL lane on `ubuntu-24.04` rather
  than following `ubuntu-latest`, and keep the mutation caller on the shared
  reusable workflow. Rationale: `ubuntu-24.04` is the host image the upstream
  guide verifies and asks consumers to pin; container checks show the default
  19.0.0 archive also runs on Ubuntu 26.04, but the shared mutation workflow
  has no runner selector (shared-actions issue #774). Date/Author: 2026-12-18,
  implementation agent.

- Decision: Pass `GITHUB_TOKEN: ${{ github.token }}` to the `postgres-tests`
  test step as well as to worker preparation. Rationale: `postgresql_archive`
  lists theseus-rs releases through `api.github.com`; run `50218666225` showed
  unauthenticated shared runner IPs get HTTP 403 Forbidden. The users' guide
  documents this rate limit and token remedy. Date/Author: 2026-12-18,
  implementation agent.

## Context and orientation

Before adoption, the repository was the Rust library crate `diesel-cte-ext`. At
that baseline the only harness consumer was `tests/postgres_recursive.rs` (the
feature-isolation fixtures arrived with PR #249 after adoption began), gated by
`#![cfg(all(feature = "postgres", not(coverage)))]`, with eight calls to
`shared_cluster_handle()`, template database creation and sync/async Diesel
connections. `Makefile` built `pg_worker` from source by locating the locked
`pg-embed-setup-unpriv` package with `jq`;
`tests/prepare_pg_worker_makefile.sh` tested that recipe.
`.github/workflows/ci.yml` ran `make test-prepare-pg-worker` and the coverage
lane, while the mutation workflow set `PG_PASSWORD` and assumed no worker was
needed for unprivileged runs.

At that baseline, documentation mentions of the harness lived in `README.md`,
`docs/users-guide.md`, `docs/developers-guide.md`, `AGENTS.md` and the vendored
`docs/pg-embed-setup-unpriv-users-guide.md`. The latter is superseded by
`docs/pgtestkit-users-guide.md`, together with
`docs/pgtestkit-v0-9-0-migration-guide.md`.

## Milestones

1. Baseline and assessment: record revisions, locked versions, baseline test
   counts, worker build time and cold/warm PostgreSQL test wall times; classify
   every harness site.
2. Harness migration: pin `pgtestkit = "0.9.0"`, migrate the test code, replace
   the worker source build with version-checked release installation, update
   the Makefile script tests, update the mutation workflow, and add a
   pull-request lane that executes the PostgreSQL tests.
3. Verification and evaluation: run formatting, lint, type checking, tests,
   MSRV check, real async Diesel connection tests (no separate synthetic async
   contract test was added), cold-cache and warm-cache measurements,
   repeated-run idempotence, worker-failure checks and timezone-data extraction
   checks for `UTC` and `Etc/UTC` (the PR #249 timezone-alias workaround was
   not required under `postgresql_archive` 0.22.0).
4. Documentation and postmortem: retire the old guide, update repository
   documentation, record provenance and benchmark methodology, write
   `docs/postmortems/pgtestkit-v0-9-0-adoption.md`, raise or link upstream
   findings, update related issues and PRs, push and open the draft PR.

## Concrete steps

- Update `Cargo.toml` to declare `pgtestkit` 0.9.0 and refresh the lockfile
  after that manifest change (for example with `cargo generate-lockfile`), then
  pin `smallvec` as recorded in the decision log so `pgtestkit` 0.9.0 and a
  single `ortho_config` 0.12 resolve.
- Update `tests/postgres_recursive.rs` imports to `pgtestkit::fixtures` and
  `pgtestkit::{BootstrapResult, ClusterHandle, TemporaryDatabase}`; add an
  explicit timezone assertion for a real Diesel connection if not already
  covered.
- Rewrite `Makefile` `prepare-pg-worker` to install the locked version through
  `cargo binstall` and verify `pgtestkit --version`; remove unused profile
  variables and rewrite `tests/prepare_pg_worker_makefile.sh` to cover
  successful install, reuse, metadata failure, binstall failure and version
  mismatch.
- Update `.github/workflows/ci.yml` with a pull-request step or job that
  installs the worker and runs
  `cargo test --all-features --test postgres_recursive` outside coverage,
  logging the test count. Update `.github/workflows/mutation-testing.yml` and
  its contract test for worker provisioning and the policy for `PG_PASSWORD`.
- Update repository docs and vendored-guide links; remove the superseded
  `docs/pg-embed-setup-unpriv-users-guide.md`.
- Run `make fmt`, `make check-fmt`, `make markdownlint`, `make nixie`,
  `make lint`, `make test`, `cargo +1.86 check --lib --locked --all-features`,
  `make test-prepare-pg-worker`, `make test-workflow-contracts`, and the
  PostgreSQL test binary with cold and warm caches.
- Create the postmortem and link it from issue #251 and the PR.

## Validation and acceptance

- `rg 'pg-embed-setup-unpriv|pg_embedded_setup_unpriv'` finds no active
  dependency, crate path, binary name or link; historical ADR/ExecPlans remain.
- `cargo tree -e normal --locked` shows no `pgtestkit`;
  `cargo tree -e dev --locked` shows one `pgtestkit` 0.9.0 and one
  `ortho_config` version.
- `make test` and the pull-request PostgreSQL lane pass and print a non-zero
  PostgreSQL test count (nineteen test invocations expected with
  `--all-features`: the nine existing invocations, including the two `rstest`
  search-order cases and the property test, plus two fixed UTC timezone anchors
  and eight `rstest` cases over representative non-UTC database defaults).
- Repeated `cargo test --all-features --test postgres_recursive` runs pass,
  including from a fresh binary cache and with an extraction check for
  `share/timezone/UTC` and `share/timezone/Etc/UTC`.
- `make prepare-pg-worker` succeeds from the release archive, rejects a
  version mismatch, and is idempotent.
- Upstream guides match the verified tag and all repository documentation
  gates pass.

## Idempotence and recovery

Vendoring can be rerun with the same command against the pinned commit; a
mismatch returns a diff. Worker installation reuses an existing versioned
directory only after the `pgtestkit --version` check and worker digest stamp
match. If a gate fails, read its `/tmp` log, apply the fix, and rerun
sequentially. No destructive global state is changed.

## Outcomes & Retrospective

Adopted `pgtestkit` 0.9.0 as the dev-only embedded-PostgreSQL harness. The
dependency, import paths (`pgtestkit::fixtures::shared_cluster_handle` and root
re-exports), worker provisioning (locked versioned release-archive cache via
`cargo binstall`, sibling `pgtestkit --version` check, worker digest stamp and
atomic content-bound destination install), derived `PG_EMBED_ROOT` layout,
mutation workflow setup and a pull-request `postgres-tests` CI job on
`ubuntu-24.04` are in place. The unique `PG_RUNTIME_DIR`/`PG_DATA_DIR` run base,
`PG_PASSWORD` workflow pin, source worker build and profile mapping were
retired. The library MSRV check at Rust 1.86 and the library dependency graph
are unchanged.

Measured outcomes and limitations are recorded in
[`docs/pgtestkit-adoption-assessment.md`](../pgtestkit-adoption-assessment.md)
and
[`docs/postmortems/pgtestkit-v0-9-0-adoption.md`](../postmortems/pgtestkit-v0-9-0-adoption.md),
with raw records in
[`docs/benchmarks/pgtestkit-v0-9-0-adoption-raw.csv`](../benchmarks/pgtestkit-v0-9-0-adoption-raw.csv):
worker provisioning fell from a queued source build (2178 s wall, 71 s CPU) to
an archive install (3.8 s cold, 0.5 s reuse); the PostgreSQL 18.6.0 warm suite
medians were close (2.467 s baseline versus 2.375 s adopted), while the default
19.0.0 archive was slower (3.986 s) with a larger disk footprint; cold-cache
disk and time grew with the newer PostgreSQL archives (18.6.1/19.0.0 ship
timezone data), which are likely contributors rather than the sole cause, and
the single cold runs do not isolate library overhead. Retained limitations:
`smallvec 2.0.0-beta.4` pin (upstream issue #523), sibling binary version proxy
(upstream issue #522), composite upgrade guide gap (upstream issue #524),
mutation runner selector requested from shared-actions (issue #774; the default
19.0.0 archive runs on Ubuntu 26.04 in the container check), shared-actions
issue #776 for the mutation workflow's missing `GITHUB_TOKEN` on caller setup
and test steps, root-mode execution unverified as a normal host user, and a
GitHub-hosted Ubuntu 26.04 mutation workflow dispatch (run `50568668053`) that
passed all six shards and their PostgreSQL-inclusive baselines with 55 mutants
(9 caught, 46 unviable, 0 missed), while the missing-token rate-limit risk
remains. The CI `postgres-tests` job passed 11 tests in 15.91 s on
`ubuntu-24.04` in run `50209873509` and 11 tests in 17.70 s in run
`50219721702`; the second run follows the `GITHUB_TOKEN` remedy for the HTTP
403 rate limit observed in run `50218666225`. One pre-existing workflow
contract test fails on this host because the host-wide compile wrapper rejects
`CARGO_INCREMENTAL=1`; it is unrelated to this change.

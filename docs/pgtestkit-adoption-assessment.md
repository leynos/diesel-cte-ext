# pgtestkit adoption assessment

This repository-owned document records how `diesel-cte-ext` uses the embedded
PostgreSQL test harness, which `pgtestkit` 0.9.0 capabilities each site maps
to, and the provenance of the vendored upstream guides. It complements the
shared-cluster decision in
[ADR 0001](adrs/adr-0001-adopt-shared-pg-embed-test-cluster.md), which remains
the decision record for the shared-cluster architecture, and
[ADR 0005](adrs/adr-0005-adopt-pgtestkit-for-embedded-postgresql-tests.md),
which records the adoption decision. The harness was adopted at 0.9.0 and now
uses 0.9.1; the measurements below were taken with 0.9.0.

## Vendored upstream documentation

| Local file                                 | Upstream source                  | Tag      | Commit SHA                                 |
| ------------------------------------------ | -------------------------------- | -------- | ------------------------------------------ |
| `docs/pgtestkit-users-guide.md`            | `docs/users-guide.md`            | `v0.9.1` | `7330041aec7583cea3d0ff510743ccc8b048ff43` |
| `docs/pgtestkit-v0-9-0-migration-guide.md` | `docs/v0-9-0-migration-guide.md` | `v0.9.1` | `7330041aec7583cea3d0ff510743ccc8b048ff43` |
| `docs/pgtestkit-v0-9-1-migration-guide.md` | `docs/v0-9-1-migration-guide.md` | `v0.9.1` | `7330041aec7583cea3d0ff510743ccc8b048ff43` |

The release tag `v0.9.1` resolves to commit
`7330041aec7583cea3d0ff510743ccc8b048ff43`. The crates.io `pgtestkit` 0.9.1
release has checksum
`a0e2146f1d2713adade4e4b5a48afdfd24f661a797d946d46b3300432870d009`. The
`scripts/vendor_tagged_guides_cli.py` path named in each generated header is
the vendoring tool inside an external `agent-helper-scripts` checkout, not a
script in this repository. The files were generated with `agent-helper-scripts`
revision `170c087825e98aae753c671ecee79a262264aa64`, where the two variables
name that checkout and a `pg-embed-setup-unpriv` checkout at the tag:

```sh
uv run --script \
  "$AGENT_HELPER_SCRIPTS/scripts/vendor_tagged_guides_cli.py" \
  --tag v0.9.1 \
  --repository leynos/pg-embed-setup-unpriv \
  --source "$PG_EMBED_SETUP_UNPRIV/docs" \
  --output docs \
  --map users-guide.md=pgtestkit-users-guide.md \
  --map v0-9-0-migration-guide.md=pgtestkit-v0-9-0-migration-guide.md \
  --map v0-9-1-migration-guide.md=pgtestkit-v0-9-1-migration-guide.md
```

The earlier `docs/pg-embed-setup-unpriv-users-guide.md` had no provenance
record and described 0.6.3; it was removed in favour of the imported guides.

Rerunning that command into a fresh directory produces byte-identical copies of
all three vendored files (`diff -u` returns no differences), so the import is
reproducible from the pinned checkout. The imported guides are kept verbatim,
including upstream wording such as second-person phrasing, because this
repository does not hand-edit generated imports.

## Prerequisite verification

This section records the original 0.9.0 adoption. The adoption prerequisites
were checked independently of the upstream release notes:

- crates.io published `pgtestkit` 0.9.0 on 2026-12-17 with SHA-256 checksum
  `be1bf85a822b7a7798c052977ab1936f4a7c945784401cb2a168e02ef46bd5b0`. The
  downloaded `.crate` matches that checksum.
- The annotated `v0.9.0` tag resolves to commit
  `30f421f5ffa9647fd730bff33cf708223d4b7815`; the crate's
  `.cargo_vcs_info.json` records that commit. Diffing the extracted crate's
  `src/`, `docs/` and `Cargo.toml.orig` against the tagged checkout shows no
  differences.
- The `x86_64-unknown-linux-gnu` release archive matches its published SHA-256
  checksum and contains both `pgtestkit` and `pg_worker`. `pgtestkit --version`
  reports `pgtestkit 0.9.0`; `pg_worker` has no version flag and rejects
  `--version` as an invalid operation.
- `cargo binstall --strategies crate-meta-data pgtestkit@=0.9.0` installs both
  binaries from the release archive without falling back to a source build.

## Harness inventory and classification

| Site                                            | Ownership, configuration and isolation                                                                     | `pgtestkit` 0.9.0 mapping                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | Classification                                                                       |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `Cargo.toml` dev-dependency                     | Test-only dependency with `diesel-support`.                                                                | `pgtestkit = "0.9.0"` with `diesel-support`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    | Directly migratable.                                                                 |
| `tests/postgres_recursive.rs` imports           | Hidden `test_support` module imports.                                                                      | `pgtestkit::fixtures::shared_cluster_handle` and root re-exports.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | Directly migratable.                                                                 |
| Shared cluster handle                           | Process-wide singleton, stopped by the library shutdown hook; no process-environment mutation.             | `fixtures::shared_cluster_handle`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              | Retained; documented fixture path adopted.                                           |
| `templated_database` helper                     | Per-test `TemporaryDatabase` cloned from `cte_ext_template`, unique counter names, RAII drop.              | `ensure_template_exists` and `temporary_database_from_template`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                | Directly migratable.                                                                 |
| Sync Diesel connection                          | `diesel_connection` against the temporary database; Diesel runs `SET TIME ZONE 'UTC'`.                     | Same documented helper; `SHOW TIME ZONE` regression test immediately after connect, with the temporary database default timezone set to `America/New_York` first.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | Retained; verified.                                                                  |
| Async Diesel connection                         | Builds a Tokio runtime in a synchronous test and connects to `temp_db.url()`.                              | Shared cluster handle stays synchronous; URL is passed to `AsyncPgConnection`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | Retained; `async-api` feature not needed.                                            |
| Timezone regression coverage                    | Sync and async Diesel tests checked `SHOW TIME ZONE` after setting a non-UTC database default.             | Fixed-zone anchors plus a deterministic `rstest` table over eight representative non-UTC IANA defaults; each case verifies the recorded database default before checking both connections report `UTC`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | Review-driven enhancement; verified.                                                 |
| `Makefile` `prepare-pg-worker`                  | Source-built `pg_worker` located by package name; profile derivation; version only implied by lockfile.    | Orchestrates `scripts/resolve_pgtestkit_version.sh` (query unit printing the single validated version) and `scripts/prepare_pg_worker.sh` (installation and publication unit). Caches the release archive under `target/pgtestkit-<version>` with `cargo binstall` under an exclusive `flock`; requires a single `pgtestkit` version in root `cargo metadata --locked`; checks that every `pgtestkit` entry in the feature-isolation fixture lockfile resolves that same single version; verifies `pgtestkit --version` and a worker digest stamp; atomically installs the archive worker to `PG_WORKER_PATH` (including custom filenames). The `fetch-locked` prerequisite and both scripts preserve the Makefile's `CARGO` override as a command with arguments such as `cargo +stable` or as an existing executable path, including paths containing spaces. | Requires adaptation.                                                                 |
| `tests/prepare_pg_worker_makefile.sh`           | Contract tests for profile mapping and fail-fast flow.                                                     | Entry script plus sourced fixtures/assertions, fake tool doubles, case and failure-case scripts, each under the 400-line code-file limit. Covers archive install, reuse, stale destination and tampered archive replacement, missing archive worker reinstall, custom filename, root metadata version problems, version mismatch, fixture lockfile mismatch (including multiple versions), missing worker, checksum failure, forced release-lock failure, `CARGO` command and spaced-executable overrides and failure paths.                                                                                                                                                                                                                                                                                                                                    | Requires adaptation.                                                                 |
| `PG_RUNTIME_DIR`/`PG_DATA_DIR`/unique run base  | Unique target-local run base and sticky bit from 0.6.3 rerun workaround.                                   | `PG_EMBED_ROOT=target/pg-embed` gives a project-local derived root with per-cluster data slots, per-slot passwords, concurrency isolation and dead-slot sweeping.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | Workaround retired; verified by repeated and concurrent runs.                        |
| `pg_worker` provisioning (`PG_EMBEDDED_WORKER`) | Exported by `make test`; direct callers export manually.                                                   | Required for every lifecycle since 0.9.0; discovered on `PATH`, supplied through the API (`TestBootstrapConfig::with_worker_binary`), or named by `PG_EMBEDDED_WORKER` when set. The Makefile exports `PG_EMBEDDED_WORKER` to its recipes.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      | Retained and documented.                                                             |
| CI `build-test` coverage lane                   | Runs under `cargo llvm-cov`, which sets `cfg(coverage)` and compiles PostgreSQL tests to zero tests.       | New `postgres-tests` pull-request job runs `make test-postgres` outside coverage.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | New lane.                                                                            |
| Mutation workflow `PG_PASSWORD`                 | Workaround for random passwords in 0.6.3 persistent clusters.                                              | Derived-root per-cluster slots give each test process its own slot and password file; `setup-commands` requires a single `pgtestkit` version in `Cargo.lock`, installs the matching `pg_worker` onto `PATH` and verifies its sibling `pgtestkit --version`; its separate ephemeral step omits the Make target's cache, lock, digest stamp and fixture-lockfile alignment, as documented in the developers' guide.                                                                                                                                                                                                                                                                                                                                                                                                                                               | Removed; verified by repeated runs.                                                  |
| Mutation workflow runner image                  | Reusable workflow hard-codes `ubuntu-latest`, currently Ubuntu 26.04, and has no runner input.             | The upstream guide's Ubuntu 26.04 gap was measured with PostgreSQL 17.11.0, which lacks bundled `libxml2.so.2`; the 18.6.1 and 19.0.0 archives bundle that library and pass preflight and server start on Ubuntu 26.04 in a container check. Default selection resolves 19.0.0. Shared-actions issue #774 requests a runner selector for callers pinning older archives.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | Not a blocker for the current default; upstream runner-selector enhancement tracked. |
| `.github/workflows/ci.yml` tzdata/`TZDIR`       | Ensures timezone database exists.                                                                          | `pgtestkit` still needs host `tzdata`/`TZDIR`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | Retained.                                                                            |
| Timezone alias workaround (PR #249 only)        | Restores hard links dropped by old `postgresql_archive`.                                                   | 0.9.0 uses `postgresql_archive` 0.22.0, which extracts hard links. The workaround script and Make target were removed when PR #249 was merged into the adoption branch.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         | Removed; verified on 18.6.1 and 19.0.0 caches.                                       |
| PR #249 feature-isolation fixtures              | `postgres-sync` and `postgres-async` dev-depend on `pg-embed-setup-unpriv` 0.6.3 and use the setup helper. | Both fixtures use `pgtestkit` 0.9.0, `pgtestkit::fixtures::shared_cluster_handle`, and the shared `PG_WORKER_PATH`/`PG_EMBED_ROOT` settings; `prepare-pg-worker` requires a single root `pgtestkit` version and checks that every fixture lockfile entry resolves it; the setup and alias scripts and Make target are removed.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  | Migrated after merging PR #249 into the adoption branch.                             |

## Cross-cutting harness concerns

- **Lifecycle ownership and cleanup.** `shared_cluster_handle()` owns the
  process-wide cluster, including its shutdown hook; each test owns a
  `TemporaryDatabase` dropped on scope exit. Derived-root slots and dead-slot
  sweeping replace the old per-invocation base. The repository has no custom
  timeout, retry, cancellation or cleanup code; `pgtestkit`'s defaults govern
  them.
- **Settings sourcing.** The Makefile exports `PG_EMBEDDED_WORKER` and
  `PG_EMBED_ROOT`; the library reads the remaining settings from its defaults.
  The repository uses no `.pg.toml`, `PG_CONFIG_PATH`, or in-process
  environment mutation, so the 0.9.0 injected-environment APIs are not needed
  by these tests.
- **Privilege and platform.** Local and CI PostgreSQL tests run unprivileged.
  `pgtestkit` owns the root-to-`nobody` worker path, which was not verified
  locally as a normal host user because `sudo` requires a password; a container
  check on Ubuntu 26.04 ran `pgtestkit` as root with the worker and `initdb`
  running as `nobody`, then `pg_ctl start` and
  `psql -Atc "SELECT version(); SHOW TIME ZONE;"` as `nobody` returned
  PostgreSQL 19.0 and `UTC`. CI runs on Linux (`ubuntu-24.04` for the
  PostgreSQL lane). macOS and Windows are out of scope for this suite.
- **Errors and observability.** Bootstrap and worker failures surface as typed
  `BootstrapError` values (for example `WorkerBinaryMissing`) and propagate
  through the test `Result`; a missing worker or invalid `PG_EMBEDDED_WORKER`
  fails the test rather than skipping it. The repository does not install a
  tracing subscriber in tests.

## Requirements and boundaries

The harness must remain a dev-dependency only, preserve `rust-version = "1.86"`
and the library-only MSRV check, keep backend and async feature selection
independent, run against a real `PostgreSQL` cluster with per-test template
clones, and avoid process-environment mutation. No site requires an undocumented
`pgtestkit` API. `pg_worker` has no version query at 0.9.0, so alignment is
checked through the sibling `pgtestkit --version` binary from the same release
archive (upstream issue
[#522](https://github.com/leynos/pg-embed-setup-unpriv/issues/522)). The
`smallvec 2.0.0-beta.4` pin that 0.9.0 needed is gone: 0.9.1 fixes upstream
issue [#523](https://github.com/leynos/pg-embed-setup-unpriv/issues/523).

## Representative workloads

Baseline measurements were recorded at revision `ff84d79` (`main`) before
migration. The detailed methodology, raw runs recorded in
[`docs/benchmarks/pgtestkit-v0-9-0-adoption-raw.csv`](benchmarks/pgtestkit-v0-9-0-adoption-raw.csv)
and before/after comparison are recorded in
[`docs/postmortems/pgtestkit-v0-9-0-adoption.md`](postmortems/pgtestkit-v0-9-0-adoption.md).

## Verification status

Locally verified on 2026-12-17 and 2026-12-18:

- `make test-postgres` runs 11 PostgreSQL tests from warm caches, including sync
  and async tests that point the temporary database's default timezone at
  `America/New_York` through the admin connection and then assert that a fresh
  Diesel connection reports `SHOW TIME ZONE` as `UTC`, so the assertion fails
  unless Diesel's own `SET TIME ZONE 'UTC'` ran against the extracted server.
  The strengthened test binary also passed all 11 tests in 26.02 s from a fresh
  PostgreSQL 19.0.0 cache; its output is retained in
  [`docs/benchmarks/pgtestkit-v0-9-0-fresh-cache-strengthened.txt`](benchmarks/pgtestkit-v0-9-0-fresh-cache-strengthened.txt).
  A later review round adds one bounded `proptest` over eight representative
  non-UTC IANA database defaults, verifying each recorded default before
  checking both sync and async Diesel connections report `UTC`. A subsequent
  review replaces the random selection with a deterministic `rstest` table
  covering all eight defaults; the suite now runs 19 PostgreSQL tests, while
  the measurements above were taken with 11.
- `make test` passed with all targets enabled: 11 PostgreSQL tests in 2.49 s,
  91 build-standard contract tests, 29 unit tests, the SQLite and property
  suites, and 2 trybuild compile-fail tests. `make lint`, `make typecheck`,
  `make check-fmt`, `make markdownlint`, `make nixie`,
  `make test-prepare-pg-worker`, and
  `RUSTFLAGS="" cargo +1.86 check --lib --locked --all-features` passed. The
  workflow contract suite reported 38 passed and 1 failed: the pre-existing
  `build_footprint_test.py::test_the_documented_incremental_override_turns_incremental_back_on`
  failure caused by the host-wide compile wrapper rejecting
  `CARGO_INCREMENTAL=1`. The new and edited PostgreSQL workflow contract tests
  passed directly (11 passed).
- `make prepare-pg-worker` caches the locked release in
  `target/pgtestkit-<version>` under an exclusive lock, requires a single root
  `pgtestkit` version from `cargo metadata --locked` and checks that every
  `pgtestkit` entry in the feature-isolation fixture lockfile resolves it
  (contract tests supply two root versions and change the fixture lockfile to
  0.8.0 and to both 0.9.0 and 0.8.0, confirming each case fails before any
  `cargo binstall` or fixture run), reuses the cache only with a matching
  `pgtestkit --version` and worker digest stamp, replaces a stale or
  non-executable destination or a tampered archive worker, reinstalls when the
  archive worker is missing, serializes concurrent preparations held at a
  deterministic lock rendezvous, stops before verification or publication when
  signalled during installation, accepts a custom `PG_WORKER_PATH` filename,
  and rejects mismatched output.
- Repeated and concurrent processes sharing `PG_EMBED_ROOT` pass without
  `PG_PASSWORD`, leave no live `postgres` or `pg_worker` processes, and sweep
  dead data slots.
- Fresh PostgreSQL 18.6.1 and 19.0.0 caches contain `share/timezone/UTC` and
  `share/timezone/Etc/UTC`.
- A missing worker fails with `BootstrapErrorKind::WorkerBinaryMissing`; an
  invalid `PG_EMBEDDED_WORKER` path reports the path and I/O error.
- Revalidated the merged tree on 2026-12-18/19: `make test-postgres` passed
  all 12 PostgreSQL tests in 34.86 s from a fresh PostgreSQL 19.0.0 cache;
  `make test` passed with 12 PostgreSQL tests in 4.62 s, 29 unit tests, 91
  build-standard contract tests, 1 search property test, 4 `sqlite_recursive`
  tests, 4 `sqlite_statement_cache` tests, 2 trybuild tests and 3 example tests;
  `make test-feature-isolation` passed 16 harness tests including the ignored
  matrix test proving the migrated `postgres-sync` and `postgres-async`
  fixtures run against `pgtestkit`; `make lint`, `make typecheck`,
  `make check-fmt`, `make markdownlint` and
  `RUSTFLAGS="" cargo +1.86 check --lib --locked --all-features` passed.
  `make test-workflow-contracts` reported 44 passed and the same pre-existing
  host-only `build_footprint_test` failure; `make test-prepare-pg-worker`
  passed.
- Revalidated the review-repair state on 2026-12-19: `make test-postgres`
  passed all 19 PostgreSQL tests in 3.95 s, including the eight `rstest`
  timezone cases and two fixed anchors; `make test` passed all targets with 19
  PostgreSQL tests in 2.79 s, 29 unit tests, 91 build-standard contract tests,
  1 search property test, 4 `sqlite_recursive` tests, 4
  `sqlite_statement_cache` tests, 2 trybuild tests and 3 example tests;
  `make lint`, `make typecheck`, `make check-fmt`, `make markdownlint`,
  `make spelling` and `make test-prepare-pg-worker` (with the multiple-version
  fixture lockfile contract case) passed.
- Rerunning the vendoring command produces byte-identical guides.
- A rootless Podman `ubuntu:26.04` container test on 2026-12-18 confirmed that
  the PostgreSQL 18.6.1 and 19.0.0 archives bundle `libxml2.so.2` and
  `libgssapi_krb5.so.2`, pass `pgtestkit`'s runtime preflight (`pgtestkit`
  setup exited 0 for both), and that `postgres` 19.0 starts as `nobody` and
  answers `SELECT version(); SHOW TIME ZONE;` with `PostgreSQL 19.0` and `UTC`.
  The 17.11.0 archive failed the preflight on the same image with
  `libxml2.so.2` and `libgssapi_krb5.so.2` unresolved, matching the upstream
  guide's measured gap. The bare container lacked host `tzdata`; mounting
  `/usr/share/zoneinfo` supplied it, as the GitHub `ubuntu-26.04` runner image
  does.
- GitHub Actions run `50209873509` on commit `93157b1` ran the `postgres-tests`
  job successfully on `ubuntu-24.04`: 11 tests passed, 0 failed, in 15.91 s
  (job from 02:32:49 to 02:35:10 UTC, about 2 minutes 21 seconds including
  checkout, setup, package installation, worker installation and compilation),
  and the library MSRV job passed. Its `build-test` job failed spelling checks
  in the postmortem (`parameterised`, `serialises`), fixed in commit `dd39283`.
- GitHub Actions run `50218666225` on commit `79332cc` failed all 11 PostgreSQL
  tests with HTTP 403 from the theseus-rs release listing because the test step
  did not set `GITHUB_TOKEN`; `postgresql_archive` looks up the default release
  through `api.github.com`, where unauthenticated shared runner IPs hit rate
  limits. Commit `17664a3` passes `GITHUB_TOKEN: ${{ github.token }}` to the
  test step and pins it in the lane contract test. Run `50219721702` on
  `17664a3` then passed `postgres-tests`: 11 tests in 17.70 s, job from
  03:46:52 to 03:49:01 UTC (about 2 minutes 9 seconds).
- GitHub Actions run `50232807642` on commit `b4cf302` passed all jobs:
  `postgres-tests` ran 11 tests in 19.96 s (job from 05:31:15 to 05:33:47 UTC,
  about 2 minutes 32 seconds), `msrv` passed, and `build-test` including
  coverage and the workflow contract tests passed. Run `50241449232` on commit
  `1ed3432` also passed all jobs: `postgres-tests` ran 11 tests in 19.71 s (job
  from 06:37:22 to 06:39:48 UTC, about 2 minutes 26 seconds), `msrv` passed, and
  `build-test` including coverage and workflow contracts passed. Run
  `50247601042` on commit `809361a` also passed all jobs: `postgres-tests` ran
  11 tests in 17.96 s (job from 07:22:41 to 07:25:22 UTC, about 2 minutes 41
  seconds), `msrv` passed, and `build-test` including coverage and workflow
  contracts passed.
- Revalidated the review-repair state on 2026-12-20: CI run `50567455182` on
  `9792c84` passed all jobs (`postgres-tests` 19 tests, `feature-isolation` 16
  tests, `build-test` including 50 workflow-contract tests, `msrv`); local
  `make test` on `9792c84` passed all targets with 19 PostgreSQL tests in 4.10
  s, 29 unit tests, 91 build-standard contract tests, 1 search property test, 4
  `sqlite_recursive` tests, 4 `sqlite_statement_cache` tests, 2 trybuild tests
  and 3 example tests. A manual dispatch of the mutation workflow (run
  `50568668053`) at `9792c84` passed on GitHub-hosted Ubuntu 26.04.1 LTS: the
  setup commands installed `pgtestkit` 0.9.0 and `pg_worker` with
  `cargo binstall`, all six shards' unmutated baselines passed including all 19
  PostgreSQL tests (15.00 s in shard 3), and cargo-mutants ran 55 mutants (9
  caught, 46 unviable, 0 missed or timed out).

Unverified: root-to-`nobody` execution on the host as a normal user (`sudo`
requires a password; covered only by the container check above) and the
mutation workflow's behaviour when an archive download hits the unauthenticated
shared-runner rate limit (shared-actions issue
[#776](https://github.com/leynos/shared-actions/issues/776)); run `50568668053`
completed the setup commands and PostgreSQL tests without hitting it.

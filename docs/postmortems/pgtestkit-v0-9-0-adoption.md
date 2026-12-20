# Post-adoption postmortem: pgtestkit v0.9.0

This postmortem evaluates the adoption of `pgtestkit` 0.9.0 by `diesel-cte-ext`
on 2026-12-17. The migration replaced `pg-embed-setup-unpriv` 0.6.3, crossing
the 0.7.0, 0.8.0 and 0.9.0 releases. It records what the documentation
supplied, what the measurements show, where the application programming
interface (API) fitted or did not fit, the engineering cost, and the upstream
changes that would reduce friction for the next adopter. The harness inventory
and provenance record live in
[`docs/pgtestkit-adoption-assessment.md`](../pgtestkit-adoption-assessment.md).

## Context

- Repository revision before adoption: `ff84d79` (`main`).
- Previous harness: `pg-embed-setup-unpriv` 0.6.3 with `diesel-support`;
  `postgresql_embedded`, `postgresql_archive` and `postgresql_commands` 0.20.2;
  `ortho_config` 0.5.0; `sqlx` 0.8.6; `diesel` 2.3.14; `diesel-async` 0.9.2.
- Adopted harness: `pgtestkit` 0.9.0 with `diesel-support`;
  `postgresql_embedded`, `postgresql_archive` and `postgresql_commands` 0.22.0;
  `ortho_config` 0.12.0; `sqlx` 0.9.1; `diesel` and `diesel-async` unchanged.
- Library `rust-version` stayed at `1.86`; the locked toolchain stayed at
  `1.99.1`. The dev-only harness dependency declares Rust 1.94.
- The harness remains a dev-dependency only; `pgtestkit` does not appear in the
  normal or library dependency graph.
- At adoption time the repository's PostgreSQL consumer was
  `tests/postgres_recursive.rs`, which uses one shared cluster per test process
  and a template-cloned `TemporaryDatabase` per test. The shared-cluster
  architecture from ADR 0001 was retained. After merging `main`, the
  feature-isolation fixtures `postgres-sync` and `postgres-async` are the
  second consumer; they were migrated from `pg-embed-setup-unpriv` 0.6.3 to
  `pgtestkit` 0.9.0 with the same shared-cluster helper and derived root.

## Documentation findings

### What worked

- The v0.9.0 migration guide's task 8 (dependency, crate path and setup command
  rename) and task 7 (`fixtures` module) were directly actionable. Moving the
  imports from `pg_embedded_setup_unpriv::test_support::shared_cluster_handle`
  to `pgtestkit::fixtures::shared_cluster_handle` and the root
  `BootstrapResult`, `ClusterHandle` and `TemporaryDatabase` re-exports was
  mechanical.
- The migration guide correctly warned that `pg_worker` is required for every
  lifecycle, including unprivileged runs, and that bootstrap preparation alone
  can succeed without it. This matched the observed failure: without a worker
  the test failed at cluster start with
  `BootstrapErrorKind::WorkerBinaryMissing` rather than during preparation.
- The users' guide's "Per-cluster data directories" and "Password-file
  locations" sections were accurate and detailed enough to justify retiring the
  custom per-invocation run base. The documented behaviour (install tree shared
  under `<root>/install`, data slots
  `<root>/data/<pid>-<nanoseconds>-<counter>`, per-slot `.lock` and `.pgpass`,
  dead-slot sweeping and claim guard) matched observed directory state across
  repeated and concurrent runs.
- The v0.7.0 guide explained the `postgresql_archive` 0.22.0 hard-link
  extraction fix. A fresh extraction of PostgreSQL 18.6.1 and 19.0.0 contained
  `share/timezone/UTC` and `share/timezone/Etc/UTC`, and Diesel's
  `SET TIME ZONE 'UTC'` succeeded in both sync and async connections: two new
  tests point the temporary database's default timezone at `America/New_York`
  through the admin connection, then connect with Diesel and query
  `SHOW TIME ZONE` immediately after `establish`, so the assertion fails unless
  Diesel's own setup replaced that default. The strengthened binary passed all
  11 tests in 26.02 s from a fresh 19.0.0 cache; its output is retained in
  [`docs/benchmarks/pgtestkit-v0-9-0-fresh-cache-strengthened.txt`](../benchmarks/pgtestkit-v0-9-0-fresh-cache-strengthened.txt).
- The users' guide's "Known gap: Ubuntu 26.04" section was explicit and
  actionable: it names the missing `libxml2.so.2`, says installing packages
  does not help, and asks consumers to pin PostgreSQL Continuous Integration
  (CI) lanes to `ubuntu-24.04`. GitHub's `ubuntu-latest` resolved to
  `ubuntu-26.04` in this repository's CI run `50093220812` on 2026-12-17, so
  the new `postgres-tests` job pins `ubuntu-24.04`. The guide measured that gap
  with the PostgreSQL 17.11.0 archive. The container check found that the later
  18.6.1 and 19.0.0 archives bundle `libxml2.so.2` and `libgssapi_krb5.so.2`
  and pass the preflight and start on Ubuntu 26.04, while 17.11.0 fails with
  both SONAMEs unresolved; the guide's known-gap wording is therefore
  archive-version specific rather than universal.
- The users' guide's troubleshooting table and "Download rate limits" note
  correctly advise setting `GITHUB_TOKEN` when runners hit GitHub rate limits.
  CI run `50218666225` on commit `79332cc` failed all 11 PostgreSQL tests with
  HTTP 403 from the theseus-rs release listing because the test step omitted
  the token; the lane now passes the repository token to that step.

### Gaps and friction

- **Archive-specific Ubuntu 26.04 guidance.** The users' guide's "Known gap:
  Ubuntu 26.04" says the staged `postgres` cannot load there, but that was
  measured with the PostgreSQL 17.11.0 archive; the 18.6.1 and 19.0.0 archives
  bundle `libxml2.so.2` and `libgssapi_krb5.so.2` and run on Ubuntu 26.04 (see
  "What worked" above). The wording led this adoption to assume the mutation
  workflow on `ubuntu-latest` was blocked until a container check disproved it.
  Tracked upstream as
  [issue #534](https://github.com/leynos/pg-embed-setup-unpriv/issues/534).
- **Cross-release upgrade path.** The published guides are per adjacent release
  (`v0-7-0`, `v0-8-0`, `v0-9-0`). The v0.9.0 guide addresses consumers on 0.8.0
  and does not link the intermediate guides; they were found through deep links
  in the users' guide. Adopting from 0.6.3 required reading all three guides to
  discover the Rust 1.94 floor, non-durable test clusters, the Linux orphan
  watcher, the 0.8.0 runtime preflight and `ortho_config` 0.11, and the 0.9.0
  rename and worker requirements. This is tracked upstream as
  [issue #524](https://github.com/leynos/pg-embed-setup-unpriv/issues/524).
- **Worker version query.** The migration guide and users' guide state that
  both release archives contain the matching `pgtestkit` and `pg_worker`
  binaries, but `pg_worker` rejects `--version` and `--help` as unknown
  operations. Checking alignment therefore has to use the sibling
  `pgtestkit --version` binary and a separate executable check. This is tracked
  upstream as
  [issue #522](https://github.com/leynos/pg-embed-setup-unpriv/issues/522).
- **Fresh resolver 2 resolution and the declared MSRV.** The v0.7.0 guide
  states a Rust 1.94 minimum, and the crate declares `rust-version = "1.94"`. A
  fresh `cargo generate-lockfile` in this repository, which sets
  `resolver = "2"`, selected `smallvec 2.0.0-rc.2` (`rust-version = "1.100"`)
  through `serde-saphyr 0.0.6` and `ortho_config` 0.12.0. A resolver 3
  resolution (or Rust-version-aware fallback) selected `smallvec 2.0.0-beta.4`
  (`rust-version = "1.86"`). The lockfile is pinned to `2.0.0-beta.4` with
  `cargo update -p smallvec@2.0.0-rc.2 --precise 2.0.0-beta.4`. This is tracked
  upstream as
  [issue #523](https://github.com/leynos/pg-embed-setup-unpriv/issues/523).
- **`fixtures::shared_cluster_handle` discoverability.** The `fixtures` module
  documentation and the v0.9.0 migration guide name the shared-cluster family,
  and the users' guide describes `shared_test_cluster`,
  `shared_test_cluster_handle` and `shared_cluster`; the direct
  `shared_cluster_handle()` entry point is described in the module
  documentation and elsewhere in the users' guide, but is not shown in the
  "Shared cluster fixture for fast test isolation" example block. It was easy
  to find by reading `fixtures.rs`, but an explicit example would shorten the
  search.
- **Upstream source and ADRs consulted.** The users' and migration guides
  answered the main questions. Understanding the derived-root slot sweep, the
  orphan watcher and the runtime preflight details required reading the users'
  guide's per-cluster section, ADR 0005 and the 0.7.0/0.8.0 guides. Reading the
  source was needed to confirm that `shared_cluster_handle` is exported from
  `pgtestkit::fixtures` and that `pg_worker` really has no version flag.
- **`ensure_worker_env` removal.** The repository did not use
  `test_support::ensure_worker_env`, which 0.9.0 removed without mentioning it
  in the changelog or migration guide; this is already tracked upstream as
  [issue #521](https://github.com/leynos/pg-embed-setup-unpriv/issues/521).

## Performance findings

### Method

Measurements were taken on a 24-logical-CPU, 125 GiB RAM Rocky Linux 10 host
(kernel `6.12.0-211.62.1.el10_2.x86_64`) with Rust and Cargo 1.99.1. The host
was shared with other agents through the `build-limits-rustc` compile admission
pool, so compile wall times include queueing and are not comparable between
runs. Test binaries were built in the debug test profile with `--all-features`
and `RUSTFLAGS="-D warnings -Clink-arg=-fuse-ld=mold"`. The baseline test
binary was built from `ff84d79` (9 test invocations); the migrated binary from
the adoption branch (11 invocations, including the two new UTC tests). Each run
was wrapped by a runner that records wall time, `getrusage` user/system CPU and
maximum RSS, and samples summed descendant RSS from `/proc` every 50 ms.

The baseline used `pg-embed-setup-unpriv` 0.6.3 and pinned
`PG_VERSION_REQ==18.6.0`: 0.6.3's `postgresql_archive` 0.20.2 predates the
hard-link timezone fix, so the newer 18.6.1+ archives are not an equivalent
baseline. The migrated binary was measured both with the same `=18.6.0` pin and
with the default requirement, which resolved to the newest published archive,
PostgreSQL 19.0.0. Cold runs used a fresh `PG_BINARY_CACHE_DIR` and root; warm
runs reused the binary cache and root. The normalized raw records from those
runs are committed in
[`docs/benchmarks/pgtestkit-v0-9-0-adoption-raw.csv`](../benchmarks/pgtestkit-v0-9-0-adoption-raw.csv);
the numbers below are from those records.

### Worker provisioning

`make prepare-pg-worker` changed from building the locked `pg_worker` from
source to caching the release archive for the locked `pgtestkit` version in
`target/pgtestkit-<version>` under an exclusive lock, verifying the sibling
`pgtestkit --version` and a worker digest stamp, and atomically copying the
archive worker to `PG_WORKER_PATH`.

| Measurement (one run per scenario) | Baseline (source build)           | Adopted (archive install)                              |
| ---------------------------------- | --------------------------------- | ------------------------------------------------------ |
| `make prepare-pg-worker` wall      | 2178.291 s (one run, 36 m queued) | 3.826 s cold; 0.537 s reuse; 0.530 s stale replacement |
| User/system CPU                    | 55.222 s / 15.890 s               | 0.757 s / 0.450 s cold; 0.297 s / 0.216 s reuse        |
| Installed worker size              | 168,159,920 bytes (debug build)   | 6,614,248 bytes (release archive)                      |

_Table 1: Worker provisioning before and after adoption._ The baseline wall
time was dominated by waiting in the shared compile queue; its 71 s of CPU time
is the part attributable to the build itself. The adopted install took about
3.8 s cold and about 0.5 s on reuse, including `cargo fetch --locked`,
`cargo metadata --locked`, and the version and digest checks. Earlier
pre-repair measurements (2.568 s cold, 1.242 s reuse, and 4.431 s drift
replacement) are also retained in the raw records.

### PostgreSQL test workloads

| Workload                                       | Baseline 0.6.3, PG 18.6.0 (9 tests) | Adopted 0.9.0, PG 18.6.0 (11 tests) | Adopted 0.9.0, default PG 19.0.0 (11 tests) |
| ---------------------------------------------- | ----------------------------------- | ----------------------------------- | ------------------------------------------- |
| Single test, cold binary cache                 | 18.995 s                            | 3.597 s                             | 21.456 s                                    |
| Single test, warm cache                        | 1.180 s                             | 1.380 s                             | 1.319 s                                     |
| Full suite, parallel, warm cache (median of 3) | 2.467 s (2.548, 2.348, 2.467)       | 2.375 s (2.375, 2.651, 2.361)       | 3.986 s (2.989, 4.542, 3.986)               |
| Full suite, serial, warm cache (median of 2)   | 3.174 s (3.116, 3.232)              | 3.060 s (2.803, 3.317)              | not measured                                |
| Full suite, fresh root + warm binary cache     | 2.562 s                             | 2.573 s                             | not measured                                |
| Full suite, cold binary cache + fresh root     | 8.102 s                             | 4.422 s                             | 8.541 s (18.6.1: 5.543 s)                   |
| Two concurrent processes on one shared root    | 2.681 / 2.750 s                     | 3.014 / 3.119 s                     | not measured                                |
| Peak summed descendant RSS, warm parallel      | 87,460-88,160 kB                    | 76,756-93,076 kB                    | 93,552-100,848 kB                           |
| Peak summed descendant RSS, cold full          | 102,940 kB                          | 70,704 kB                           | 118,292 kB                                  |
| Disk: binary cache / derived root              | 44 MB / 44 MB                       | 44 MB / 44 MB                       | 131 MB / 129 MB                             |

_Table 2: PostgreSQL test workload timings and resources before and after
adoption._ Cold timings include network download, extraction and `initdb`; each
cold figure is from one run and includes shared-host load, so it does not
isolate a cause. The PostgreSQL 18.6.1 and 19.0.0 archives are substantially
larger (129-131 MB extracted) than the 18.6.0 archive (44 MB): the 18.6.0 build
reported `--with-system-tzdata=/usr/share/zoneinfo` and did not ship the zone
database, while 18.6.1 and 19.0.0 ship it, extracted through hard links by
`postgresql_archive` 0.22.0. The larger disk footprint is an upstream
archive-content change, not `pgtestkit` library overhead. Archive size and
download time are likely contributors to the longer cold 19.0.0 run, not its
sole cause; the 18.6.1 and 19.0.0 cold full-suite runs differ by about three
seconds (5.543 s versus 8.541 s) despite both archives being large. The
baseline and adopted PostgreSQL 18.6.0 warm medians are close (2.467 s versus
2.375 s), and the adopted median includes two extra tests. The default
PostgreSQL 19.0.0 warm median (3.986 s) is higher, consistent with the larger
archive; the unchanged-within-noise conclusion applies only to the same-version
comparison.

`make test-postgres` (which runs `prepare-pg-worker`, then
`cargo test --all-features --test postgres_recursive`) took 22.206 s with a
fresh PostgreSQL 19.0.0 binary cache, and 6.089 s and 4.526 s on warm reused
roots. The test binary's own reported times were 19.77 s cold and 3.62 s / 2.68
s warm, so most of the warm difference is Cargo startup and the Makefile setup
steps.

In pull-request CI run `50209873509` (workflow run on commit `93157b1`), the new
`postgres-tests` job took 2 minutes 21 seconds from job start (02:32:49 UTC)
to completion (02:35:10 UTC) on `ubuntu-24.04`: checkout, Rust setup,
`apt-get install tzdata libxml2 libgssapi-krb5-2`, `make prepare-pg-worker`, a
cold-cache debug build of `postgres_recursive` and 15.91 s for the 11 tests.
That duration includes runner setup and a cold compile; it is not comparable to
the warm local timings above, and a cached build should be shorter. In run
`50218666225` on commit `79332cc`, the same lane failed all 11 tests in 12.44 s
with HTTP 403 Forbidden from `api.github.com`; after the test step received
`GITHUB_TOKEN`, run `50219721702` on `17664a3` passed 11 tests in 17.70 s (2
minutes 9 seconds from job start to completion), so the unauthenticated release
lookup is a real shared-runner hazard rather than a theoretical one. Run
`50232807642` on commit `b4cf302` passed all jobs: `postgres-tests` ran 11
tests in 19.96 s (job from 05:31:15 to 05:33:47 UTC, 2 minutes 32 seconds),
`msrv` passed, and `build-test` including coverage and workflow contracts
passed. Run `50241449232` on commit `1ed3432` also passed all jobs:
`postgres-tests` ran 11 tests in 19.71 s (job from 06:37:22 to 06:39:48 UTC, 2
minutes 26 seconds), `msrv` passed, and `build-test` including coverage and
workflow contracts passed. Run `50247601042` on commit `809361a` also passed
all jobs: `postgres-tests` ran 11 tests in 17.96 s (job from 07:22:41 to
07:25:22 UTC, 2 minutes 41 seconds), `msrv` passed, and `build-test` including
coverage and workflow contracts passed.

### Interpretation and limitations

- **Demonstrated:** Worker provisioning becomes seconds instead of a queued
  source build; cold testing from a fresh cache now extracts timezone data
  correctly; warm suite wall time at the same PostgreSQL 18.6.0 version is
  close to baseline (the default 19.0.0 archive is slower); concurrent
  processes sharing one derived root work; dead-slot cleanup leaves only the
  most recent `.lock`/`.pgpass` pair.
- **Not established as library overhead:** The difference between 18.6.0 and
  19.0.0 cold times and disk footprint is consistent with the published archive
  size; archive size and download time are likely contributors, not the sole
  cause. The baseline's 18.995 s cold single-test result is an outlier relative
  to its own 8.102 s cold full-suite run; network and shared-host load varied
  during these one-off cold runs.
- **Not measured:** Release-profile builds, macOS/Windows, root-to-`nobody`
  execution on this host (local `sudo` requires a password; a rootless Podman
  `ubuntu:26.04` run as root with `pg_worker` ran `initdb` and the server as
  `nobody` and returned PostgreSQL 19.0 and `UTC`), `cargo nextest`
  process-per-test behaviour, `rstest-bdd` scenarios, and coverage-instrumented
  PostgreSQL runs. The CI `postgres-tests` lane has five measured job
  durations, 2 minutes 21 seconds in run `50209873509`, 2 minutes 9 seconds in
  run `50219721702`, 2 minutes 32 seconds in run `50232807642`, 2 minutes 26
  seconds in run `50241449232`, and 2 minutes 41 seconds in run `50247601042`;
  all are single samples on shared runners.

## API flexibility and ergonomics

The test-side change is small and uses only documented public paths:

```rust
// Before
use pg_embedded_setup_unpriv::test_support::shared_cluster_handle;
use pg_embedded_setup_unpriv::{BootstrapResult, ClusterHandle, TemporaryDatabase};

// After
use pgtestkit::fixtures::shared_cluster_handle;
use pgtestkit::{BootstrapResult, ClusterHandle, TemporaryDatabase};
```

The `postgres-sync` and `postgres-async` feature-isolation fixtures received
the same import replacement and
`pgtestkit = { version = "0.9.0", features = ["diesel-support"] }`
dev-dependency; the setup-only helper and timezone-alias repair scripts added
by PR #249 were then deleted rather than adapted.

The Makefile configuration changed from a unique run base with explicit
directories to one derived root:

```make
# Before
PG_EMBEDDED_WORKER="$(PG_WORKER_PATH)" PG_RUNTIME_DIR="$(PG_RUNTIME_DIR)" \
  PG_DATA_DIR="$(PG_DATA_DIR)" cargo test --all-targets --all-features

# After
PG_EMBEDDED_WORKER="$(PG_WORKER_PATH)" PG_EMBED_ROOT="$(PG_EMBED_ROOT)" \
  cargo test --all-targets --all-features
```

- **Requirements were expressible without workarounds.** No production API
  change or hidden API was needed. The migration consisted of the dependency
  rename, import moves, a release-archive install recipe and a new CI lane. The
  existing shared-cluster and template-clone design maps directly onto
  `pgtestkit::fixtures` and `ClusterHandle`/`TemporaryDatabase`.
- **Composition and policy boundaries held.** `tests/postgres_recursive.rs`
  continued to own the fixture policy (`shared_cluster_handle`, template
  creation, per-test database names); `pgtestkit` owned bootstrap, worker
  lifecycle, password files, binary caching and cleanup. The Makefile owns
  provisioning and passes paths through `PG_*` variables; tests do not mutate
  the process environment.
- **Provisioning and cleanup.** `PG_EMBED_ROOT` replaced the hand-rolled
  `PG_EMBED_RUN_ID`/`PG_EMBED_BASE`/`PG_RUNTIME_DIR`/`PG_DATA_DIR` scheme and
  its `chmod 1777` step. Derived-root slots gave concurrency isolation and
  automatic sweep of dead slots, removing the mutation workflow's pinned
  `PG_PASSWORD` workaround. One small residue remains: the just-exited process's
  `.lock` and `.pgpass` stay until the next bootstrap in that root, which is
  documented and harmless.
- **Error friction.** Missing worker and invalid `PG_EMBEDDED_WORKER` failures
  are typed and name the setting (`WorkerBinaryMissing`) with actionable text.
  The `pgtestkit --version` check is an indirect but functioning alignment
  proxy; `pg_worker` itself offers no version flag.
- **Fit with test frameworks.** The existing `rstest` parameterized cases and
  `proptest` test ran unchanged during the evaluation runs described here, and
  the sync and async Diesel tests both passed against the shared cluster. A
  later review replaced the fixed-list timezone `proptest` with a deterministic
  `rstest` table; the recursive-search property test remains. The repository
  does not use `rstest-bdd` or `cargo nextest`; the source documentation covers
  nextest's process-per-test slots, but that workload was not exercised here.
  The blocking database helpers must be called outside a Tokio runtime; this
  test file already serializes async work through `Runtime::block_on`, so
  upstream
  [issue #515](https://github.com/leynos/pg-embed-setup-unpriv/issues/515) was
  not a blocker.
- **Boilerplate and surprises.** The migration guide's "before/after" examples
  were useful; the main surprise was the resolver 2 `smallvec` pre-release,
  which required an explicit pin, and the guide's preference for the documented
  `fixtures` module over the hidden `test_support` path. The older
  `test_support::shared_cluster_handle` path remains available for
  compatibility, so adoption followed the documented path rather than losing an
  API.

## Engineering outcomes

The adoption branch merged `main` after PR #249 (feature-isolation gate)
landed; the figures below measure the combined adoption diff against `1f094d6`
(`origin/main`), excluding the generated vendored guides and lockfiles:

- Tracked code, test and build changes (excluding Markdown, both lockfiles
  and the two benchmark records) added 1948 lines and removed 1125 lines across
  27 files. Representative changes: `Makefile` -25 net (28 added, 53 removed);
  `scripts/resolve_pgtestkit_version.sh` (64 lines, version query) and
  `scripts/prepare_pg_worker.sh` (115 lines, installation and publication);
  `tests/prepare_pg_worker_makefile.sh` with its sourced support, doubles and
  case files +638 net (916 added, 278 removed; split into a 50-line entry, a
  110-line fixture/assertion support script, a 241-line fake-tool doubles
  script, a 319-line case script and a 199-line failure-case script to respect
  the 400-line code-file limit); `postgres_lane_test.py` +168 lines;
  `mutation_testing_test.py` +110 net (126 added, 16 removed, including
  executable `setup-commands` tests); `tests/postgres_recursive.rs` with its
  two support modules added 398 lines and removed 249 (net +149; split into
  262-, 254- and 129-line modules, with two fixed timezone anchors and eight
  `rstest` cases over non-UTC defaults); `feature_isolation_job_test.py` +33
  net (35 added, 2 removed); `ci.yml` +42 net (59 added, 17 removed, covering
  both the `postgres-tests` job and the migrated `feature-isolation` job);
  `mutation-testing.yml` +19 net (31 added, 12 removed, documenting the
  ephemeral worker setup); `feature_isolation` fixture manifests and sources 4
  added / 4 removed.
- Retired with the merge: the old harness workarounds carried by PR #249,
  namely `scripts/prepare_embedded_postgres.sh`,
  `scripts/restore_postgres_timezone_aliases.py`,
  `tests/prepare_embedded_postgres_script.sh`,
  `tests/workflow_contracts/restore_postgres_timezone_aliases_test.py`, and the
  `prepare-embedded-postgres` Make target (491 lines removed across the four
  scripts) plus the `pg-embed-setup-unpriv` 0.6.3 entries in the fixture
  workspace lockfile. The feature-isolation fixtures now use `pgtestkit` 0.9.0
  and the shared `PG_WORKER_PATH`/`PG_EMBED_ROOT` settings.
- Repository-owned Markdown documentation outside the vendored guides (this
  postmortem, the ExecPlan, ADR 0005, the assessment, the developer and users'
  guides, `AGENTS.md`, `CHANGELOG.md` and `README.md`) added 1711 lines and
  removed 818 (the large removal is the superseded
  `docs/pg-embed-setup-unpriv-users-guide.md`, 701 lines; the two
  feature-isolation migration guides and PR #249's completed ExecPlan are
  excluded from this PR's diff because they arrived on `main`). The two
  committed benchmark records add 56 lines.
- Root `Cargo.lock` grew from 457 to 470 packages (+13). It removed 5 package
  names (`home`, `pg-embed-setup-unpriv`, `serde_yaml`, `target-triple`,
  `unsafe-libyaml`) and added 26, including `pgtestkit`, `ortho_config` 0.12's
  localization crates and the `saphyr` YAML parser. The normal library
  dependency graph was unchanged; `pgtestkit` appears only under
  dev-dependencies, and a single `ortho_config` version (0.12.0) remains. The
  fixture workspace lockfile changed from 467 to 453 packages after replacing
  `pg-embed-setup-unpriv` 0.6.3 with `pgtestkit` 0.9.0 and pinning
  `smallvec 2.0.0-beta.4`.
- Review-driven additions: a contributor-facing `CHANGELOG.md` entry for the
  adoption and workflow changes (distinguishing the mutation workflow's removed
  `PG_PASSWORD` pin from continued `pgtestkit` support for that variable), a
  deterministic `rstest` table over eight representative non-UTC IANA defaults
  covering both sync and async Diesel connections (replacing an earlier bounded
  `proptest` after review), and a split of the recursive search and timezone
  tests into support modules so every touched code file is below 400 lines.
- Retired mechanisms: the source `pg_worker` build, `PG_WORKER_PROFILE` and
  its debug/release profile mapping, the unique run base and sticky directory,
  the explicit `PG_RUNTIME_DIR`/`PG_DATA_DIR` pair, the `PG_PASSWORD`
  mutation-workflow pin, and PR #249's setup-only helper and timezone-alias
  repair. Added mechanisms: `test-postgres` Make target, `postgres-tests`
  pull-request CI job on `ubuntu-24.04`, and workflow contract tests for both
  PostgreSQL CI jobs.
- Retained debt and limitations: the `smallvec 2.0.0-beta.4` pin must stay
  until upstream resolution changes; the worker alignment check requires a
  single root `pgtestkit` version and matching fixture lockfile entries, then
  relies on the sibling `pgtestkit` binary plus a worker digest stamp because
  `pg_worker` exposes no version query (upstream issue #522);
  `make prepare-pg-worker` needs `cargo-binstall`, `flock` and network access
  on a first run; the mutation reusable workflow hard-codes `ubuntu-latest`,
  which now resolves to Ubuntu 26.04 and offers no runner input, so a caller
  pinning a pre-18.6.1 PostgreSQL archive cannot select `ubuntu-24.04` (raised
  as
  [shared-actions issue #774](https://github.com/leynos/shared-actions/issues/774));
  the default 19.0.0 archive runs on Ubuntu 26.04 in the container check;
  root-mode execution was not verified as a normal host user; the CI
  `postgres-tests` job can fail with HTTP 403 when an unauthenticated release
  lookup is rate-limited on shared runners (run `50218666225`), so the lane
  passes `GITHUB_TOKEN` to the test step; its passing runs on commits `93157b1`
  (11 tests, 15.91 s), `17664a3` (11 tests, 17.70 s), `b4cf302` (11 tests,
  19.96 s), `1ed3432` (11 tests, 19.71 s), and `809361a` (11 tests, 17.96 s)
  are the evidence; a manual dispatch of the mutation workflow at head
  `9792c84` (run `50568668053`) passed on GitHub-hosted Ubuntu 26.04.1 LTS: the
  setup commands installed `pgtestkit` 0.9.0 and `pg_worker`, all six shards'
  unmutated baselines passed including the 19 PostgreSQL tests, and 55 mutants
  ran (9 caught, 46 unviable, 0 missed). Its reusable workflow still does not
  pass `GITHUB_TOKEN` to caller setup or test steps
  ([shared-actions#776](https://github.com/leynos/shared-actions/issues/776)),
  so archive downloads there remain exposed to the shared-runner rate-limit
  risk; this run did not hit it.

## Upstream recommendations

1. **Worker version query** —
   [pg-embed-setup-unpriv#522](https://github.com/leynos/pg-embed-setup-unpriv/issues/522).
   Observed: `pg_worker --version` fails with
   `Error: InvalidArgs("unknown operation '--version'...")` in the 0.9.0
   release archive; provisioning has to probe the sibling
   `pgtestkit --version`. Affected boundary: `pg_worker` argument parsing /
   setup-binary documentation. Reproduction: install `pgtestkit@=0.9.0` with
   `cargo binstall`, run `pg_worker --version`. Impact: medium/low; operability
   and CI alignment. Direction: add `--version`/`-V` and `--help` before config
   loading and document the sibling check for older releases.
2. **Resolver 2 and the declared MSRV** —
   [pg-embed-setup-unpriv#523](https://github.com/leynos/pg-embed-setup-unpriv/issues/523).
   Observed: a fresh resolver 2 lockfile pulls `smallvec 2.0.0-rc.2` requiring
   Rust 1.100, contradicting the declared 1.94 MSRV. Affected boundary:
   dependency metadata (`ortho_config` 0.12 → `serde-saphyr` 0.0.6 → `smallvec`
   requirement) and migration guidance. Reproduction: a scratch crate with
   `resolver = "2"` and `pgtestkit = "0.9.0"`, then `cargo generate-lockfile`.
   Impact: medium; breaks fresh resolution below 1.100. Direction: constrain
   the pre-release requirement or document the pin or MSRV-aware resolver
   setting for resolver 2 consumers.
3. **Composite upgrade path** —
   [pg-embed-setup-unpriv#524](https://github.com/leynos/pg-embed-setup-unpriv/issues/524).
   Observed: the v0.9.0 guide does not link the v0.7.0 and v0.8.0 guides and
   addresses only 0.8.0 consumers; adopting from 0.6.3 required manually
   discovering all intermediate guides. Affected boundary: documentation
   onboarding. Example: a consumer on 0.6.3 crossing to 0.9.0 misses the MSRV,
   non-durable cluster, orphan-watcher and runtime-preflight changes unless it
   searches. Impact: low. Direction: add a migration index or "upgrading from
   earlier releases" section linked from the users' guide and each guide.
4. **Mutation workflow runner image** —
   [shared-actions#774](https://github.com/leynos/shared-actions/issues/774).
   Observed: `mutation-cargo.yml` hard-codes `runs-on: ubuntu-latest`, which
   resolved to `ubuntu-26.04` in CI run `50093220812`. The upstream guide's
   Ubuntu 26.04 gap was measured against PostgreSQL 17.11.0, whose archive
   leaves `libxml2.so.2` and `libgssapi_krb5.so.2` unresolved there; the
   current default 19.0.0 archive (and 18.6.1) bundles both libraries and
   passes the preflight, so the mutation baseline is not blocked at the current
   default. A dispatched run at `9792c84` (run `50568668053`) passed all six
   shards' baselines on GitHub-hosted Ubuntu 26.04.1 LTS. Affected boundary:
   reusable workflow runner selection. Example: a caller pinning
   `PG_VERSION_REQ==17.11.0` cannot select `ubuntu-24.04` for mutation runs.
   Impact: low for callers on the default archive, medium for callers pinning
   older archives. Direction: add a `runs-on` input (default `ubuntu-latest`)
   so callers can select `ubuntu-24.04`.
5. **Ubuntu 26.04 known-gap wording** —
   [pg-embed-setup-unpriv#534](https://github.com/leynos/pg-embed-setup-unpriv/issues/534).
   Observed: the users' guide's "Known gap: Ubuntu 26.04" and supported-host
   table say the staged `postgres` cannot load on Ubuntu 26.04; that was
   measured with the PostgreSQL 17.11.0 archive, whereas the 18.6.1 and 19.0.0
   archives bundle `libxml2.so.2` and `libgssapi_krb5.so.2`, pass the preflight
   and start on Ubuntu 26.04. Affected boundary: host-image documentation and
   consumers' CI image choice. Reproduction: run `ldd` on the staged
   executables of each archive in a bare `ubuntu:26.04` container, or run
   `pgtestkit` setup with `PG_VERSION_REQ==19.0.0` and `TZDIR` set. Impact:
   medium/low; causes unnecessary CI pins and misleads mutation-runner
   planning. Direction: qualify the gap by archive version and update the
   supported-host table.
6. **Mutation workflow token for setup and test steps** —
   [shared-actions#776](https://github.com/leynos/shared-actions/issues/776).
   Observed: `mutation-cargo.yml` at `46fdc6895e463f3b4eb6f015cdb983ba4b4e705f`
   sets `GITHUB_TOKEN` only for the cargo-mutants install step; "Run setup
   commands" and "Run mutation testing" receive no token, so caller
   `cargo binstall` and test-time GitHub release lookups can hit the same
   unauthenticated HTTP 403 seen in CI run `50218666225`; a manual dispatch at
   `9792c84` (run `50568668053`) succeeded without a token, so the failure is
   rate-limit dependent rather than deterministic. Affected boundary: reusable
   workflow step environment. Reproduction: a caller whose `setup-commands` uses
   `cargo binstall --strategies crate-meta-data` or whose tests list GitHub
   releases. Impact: medium; mutation runs can fail before testing mutants.
   Direction: expose `GITHUB_TOKEN: ${{ github.token }}` to those steps under
   the existing `contents: read` permission.

Related existing upstream reports that informed the evaluation: async database
helpers (#515), shared-cluster nextest investigation (#517), transient retry
(#516), incompatible reused data directories (#518), cache-warming helper
(#519), worker discovery when `PATH` is not inherited (#520), and the
undocumented `ensure_worker_env` removal (#521). None blocked this adoption;
the retry, nextest and async-helper gaps remain future work rather than
downstream reimplementations.

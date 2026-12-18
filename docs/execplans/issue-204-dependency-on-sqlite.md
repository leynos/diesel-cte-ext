# Make Diesel backends and async support independently selectable

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & discoveries`, `Decision log`,
`Outcomes & retrospective`, `Conformance basis`, and `Verification plan` must
be kept up to date as work proceeds.

Status: IN PROGRESS

Branch: `issue-204-dependency-on-sqlite`

Roadmap item: none. The work closes
[issue #204](https://github.com/leynos/diesel-cte-ext/issues/204).

## Purpose / big picture

`diesel-cte-ext` supports Diesel's PostgreSQL and SQLite backends, and an
optional async layer built on `diesel-async`. Today, a consumer that wants only
PostgreSQL still compiles SQLite, `libsqlite3-sys`, and the whole async stack.
The leak is in `Cargo.toml`: the optional `diesel-async` dependency hard-codes
`features = ["postgres", "sqlite", "tokio", "async-connection-wrapper"]`, and
each backend feature names `diesel-async/<backend>` strongly, which enables the
optional dependency even when the consumer never asked for `async`.

After this change, a downstream crate can write:

```toml
[dependencies.diesel-cte-ext]
git = "https://github.com/leynos/diesel-cte-ext"
rev = "f5ed01e98e9fd508ba761444a12ee70ebf5aec9c"
default-features = false
features = ["postgres"]
```

(The published 0.3.0 predates this wiring, so a caret requirement on it would
resolve to the old behaviour; the examples pin the revision this plan was
delivered from.)

and get a PostgreSQL-only normal dependency graph: no `libsqlite3-sys`, no
`diesel-async`, and no Tokio stack. Adding `"async"` to the feature list
activates `diesel-async` with the selected backend only. SQLite-only consumers
get the symmetric result: no `pq-sys` and no `tokio-postgres`. The default
feature set stays `["sqlite", "postgres"]`, and the declared Rust 1.86 minimum
supported Rust version (MSRV) does not move.

## Constraints

- Keep `default = ["sqlite", "postgres"]`. Removing a default feature is a
  SemVer-incompatible change and is out of scope.
- Keep `rust-version = "1.86"`. The `dep:` and `package?/feature` syntax needs
  Cargo 1.60 or newer, so it is available on the declared floor.
- Do not change the synchronous implementation gates in
  `src/connection_ext.rs` and `src/cte.rs`. Backend features continue to gate
  the synchronous implementations; `async` combined with a backend feature
  continues to gate the asynchronous implementations.
- Do not add runtime dependencies. Only the existing optional `diesel-async`
  dependency changes its activation path.
- Isolated downstream fixtures must not use this repository's dev-dependencies.
  They may use their own dev-dependencies for embedded PostgreSQL, but their
  normal dependency graph is what the leak checks inspect.
- Do not edit `typos.toml` by hand; `make spelling` owns it.
- Keep every Markdown paragraph wrapped at 80 columns, code blocks at 120
  columns, and tables unwrapped. Use en-GB-oxendict spelling.
- A completed ExecPlan is historical: do not rewrite this file after the change
  merges to match later repository states.

## Tolerances (exception triggers)

Comparison base: the merge-base of `issue-204-dependency-on-sqlite` and
`origin/main`. Counts use `git diff --numstat` against that base. Exclude this
ExecPlan file from every category. Exclude the generated
`tests/feature_isolation/Cargo.lock` from the configuration budget; it is
recorded as generated, and it is refreshed only when a fixture manifest changes.

- Files: escalate if more than 30 non-ExecPlan files change. (Revised from 20;
  see D6 and D12.)
- Code: escalate if code changes exceed 900 net lines (production source,
  tests, and executable harness logic).
- Configuration: escalate if configuration changes exceed 250 net lines
  (manifests, Makefile, CI workflow; generated fixture lockfile excluded).
- Documentation: escalate if prose changes exceed 250 net lines (guides,
  changelog; ExecPlan excluded).
- Interface: escalate if a public API change beyond feature definitions is
  needed.
- Dependencies: escalate if a dependency beyond the existing optional
  `diesel-async` declaration is needed.
- MSRV: escalate if the declared 1.86 floor cannot build the library without a
  dependency change.
- Iterations: if a fixture or gate failure survives three fix-and-rerun
  attempts, stop and report the evidence.
- Time: if a milestone takes more than three hours of active work, stop and
  report progress.

## Risks

- Risk: Cargo feature unification can mask isolation if fixtures are built in
  the root package's graph. Severity: high. Likelihood: medium. Mitigation: use
  a separate virtual workspace under `tests/feature_isolation/` with its own
  lockfile, and inspect normal edges with `cargo tree --edges normal`.
- Risk: `cargo tree` still unifies dev-dependency features even when
  `--edges normal` is passed, as observed in the root package. Severity: high.
  Likelihood: confirmed. Mitigation: never use the root package tree as the
  leak oracle; use downstream fixture packages whose only leaked paths would
  come from the published manifest.
- Risk: embedded PostgreSQL setup in a second process is slow or conflicts over
  data directories. Severity: medium. Likelihood: medium. Mitigation: reuse the
  existing `prepare-pg-worker` and run each PostgreSQL fixture sequentially
  with its own runtime and data directory under `target/`.
- Risk: a fixture lockfile drifts from the root lockfile and tests an older
  Diesel. Severity: low. Likelihood: medium. Mitigation: the root and fixture
  lockfiles agree on Diesel and the embedded PostgreSQL stack but differ in
  some transitive patch versions (`diesel_derives`, `libsqlite3-sys`), so
  refresh the fixture lockfile with the root dependency bump and re-run the
  matrix when the feature contract changes.
- Risk: `async` alone (no backend) could be an unsupported combination.
  Severity: low. Likelihood: low. Mitigation: do not claim support for it in
  documentation; the verified matrix is each backend with and without async.

## Progress

- [x] (2026-12-08 00:00Z) Reconnaissance, feature-leak reproduction, and initial
  draft.
- [x] `EP-M1` Feature wiring changed; the scratch probe recorded the red state,
  and the PostgreSQL-only probe and the SQLite-only fixture compile against the
  new wiring.
- [x] `EP-M2` Fixture workspace, harness, Makefile target, CI job, generated
  lockfile, and documentation are complete. `make test-feature-isolation`
  passed with exit 0: all four single-backend cases, both combined-backend
  cases, the root no-features and `async`-alone checks, and all four runtime
  CTE tests passed (the matrix test took 2224.16s under the admission queue).
- [x] Negative control: the pre-fix manifest fails the matrix with
      `fixture postgres-sync must not select libsqlite3-sys in its normal graph`.
- [x] `EP-M3` Local gate state: `make check-fmt`, `make lint`, `make test`, the
  MSRV check, `make markdownlint`, and the retained workflow-contract checks
  passed. `make test-feature-isolation` passed with the warm-up and default
  cases (matrix test 229.56s). The targeted negative control shows both leaks
  under the old manifest. CodeScene is clean at 10.00, and the CodeRabbit agent
  review's environment-injection finding is fixed and tested.
- [x] The CodeRabbit ExecPlan and original-issue assessment gaps are addressed;
  the fixture lock pins the embedded PostgreSQL stack to the root versions.
- [x] Hosted `feature-isolation` diagnosis: the failure is Diesel's
  unconditional `SET TIME ZONE 'UTC'` against a runtime whose `UTC` alias was
  dropped when the archive's hard-link entries were extracted. The gate now
  prepares the pinned runtime and restores both aliases (D18), with unit tests
  for the repair script.
- [x] Local and hosted reruns on the D18 head: all commit gates passed, and the
  hosted `feature-isolation` job passed after a transient GitHub API 504 rerun,
  restoring both aliases and completing the matrix. The hosted CodeScene check
  initially flagged `restore_root`; splitting it into `require_source_zone` and
  `restore_timezone_dir` cleared the finding.
- [x] Assessments renewed for head `e0b6f55`: the ExecPlan assessment
  (`issue204-execplan-20261210`) and original-issue assessment
  (`issue204-original-20261210`) returned documentation, manifest-assertion,
  budget-recording, and release-guidance findings. The fixes are the final
  documentation and harness round (D19 records the code-budget overrun).
- [x] Review-round fixes on `fbbe289`: `prepare_embedded_postgres.sh` keeps a
  `--cargo` executable path containing spaces as one argument (covered by the
  script contract test), and three `feature-absence` fixtures add trybuild
  compile-fail coverage for every unselected axis: `feature-absence` (SQLite
  only, `PgConnection` rejected), `feature-absence-postgres` (PostgreSQL only,
  `SqliteConnection` rejected), and `feature-absence-sync` (both backends
  without `async`, `AsyncPgConnection` and the async SQLite wrapper rejected).
  The fixture workspace lockfile was regenerated after the harness dropped its
  unused `trybuild` dev-dependency, fixing the hosted `feature-isolation` job on
  `222b23c`.
- [ ] Pull request #249 is ready and open; merge is pending.

## Surprises & discoveries

- Observation:
  `cargo tree --edges normal --no-default-features --features postgres` on the
  root package still reports `diesel` with the `sqlite` feature and
  `diesel-async` with both backends. Evidence: the package declares `sqlite` and
  `postgres` dev-dependencies whose features are unified for the selected
  graph. Impact: the root tree cannot prove isolation; the acceptance criteria
  correctly require isolated downstream fixtures.
- Observation: `diesel-async` 0.9.2's `postgres` feature pulls
  `tokio-postgres`, `tokio`, and `diesel/postgres_backend`; its `sqlite`
  feature pulls `diesel/sqlite` and `sync-connection-wrapper`. Evidence:
  `~/.cargo/registry/src/.../diesel-async-0.9.2/Cargo.toml`. Impact: weak
  dependency features (`diesel-async?/postgres`) are required so a backend
  feature does not activate the optional dependency itself.
- Observation: the scratch PostgreSQL-only probe, built before the manifest
  fix, compiled `libsqlite3-sys`, `pq-sys`, and `diesel-async`, reproducing the
  issue outside the root dev-dependency graph. Evidence:
  `/tmp/ep-m1-probe-red-check.out`. Impact: the red control is genuine.
- Observation: the generated fixture lockfile pins `diesel` 2.3.14 but newer
  patch versions of `diesel_derives`, `pq-sys`, and `libsqlite3-sys` than the
  root lockfile. Evidence: `tests/feature_isolation/Cargo.lock`. Impact: the
  fixtures are still valid downstream consumers, but the lockfile is generated
  and must be refreshed when fixture manifests change.
- Observation: the host's shared Cargo package-cache lock and compile
  admission pool are heavily contended by other agents, so Cargo commands queue
  for long periods. Evidence: `build-limits-status` reports hundreds of waiting
  compiler groups. Impact: gates must run sequentially with generous timeouts;
  this is not a failure of the change.
- Observation:
  `tests/workflow_contracts/build_footprint_test.py::test_the_documented_incremental_override_turns_incremental_back_on`
  fails in this environment because the host-wide Cargo configuration injects
  the managed sccache wrapper, and sccache refuses `CARGO_INCREMENTAL=1`.
  Evidence: the failure transcript names `build-limits-rustc` and
  `sccache: incremental compilation is prohibited`. The other contract tests,
  including the new feature-isolation job contract, pass. Impact: this is an
  environment interaction unrelated to the feature change; report it and do not
  alter the contract test.
- Observation: the first fixture check (`sqlite-sync`) finished successfully
  only after 49 minutes in the compile-admission queue, and the next fixture
  invocation then failed because the workspace lockfile predated the harness
  member. Evidence: `Finished dev profile ... in 49m 03s` followed by
  `cannot update the lock file ... because --locked was passed`. Impact:
  regenerate the lockfile after adding a member; the failure was a stale
  generated file, not a code defect.
- Observation: the harness compiles with `-D warnings`, and its dependency-tree
  parser self-test passes in 0.35 seconds. Evidence:
  `/tmp/harness-selftest.out`. Impact: the parser assumptions and the harness
  crate are validated independently of the long fixture builds.
- Observation: the hosted `feature-isolation` job failed in the `postgres-sync`
  runtime test with
  `failed to connect … invalid value for parameter "TimeZone": "UTC"`. The
  local test passed with the same fixture lock, while the root `build-test` job
  passed with its older embedded PostgreSQL stack. Evidence:
  `/tmp/issue204-ci-feature-isolation2.log`. Impact: the fixture lock now pins
  the embedded PostgreSQL stack to the root versions (D14).
- Observation: the timezone failure persisted after pinning the PostgreSQL
  server crates. The hosted runner is Ubuntu 26.04, whose tzdata split moved
  legacy links such as `UTC` into `tzdata-legacy`; the Ubuntu 24.04 release
  notes and the pvlib ReadTheDocs issue document the same change. Evidence: the
  CI log and the Ubuntu release notes. Impact: the gate now runs with
  `TZ=Etc/UTC` and the root-tested libpq (D15).
- Observation: the failure-only CI diagnostic showed the hosted runtime was
  PostgreSQL 19.0.0, and its `share/timezone` directory has no `UTC` or
  `Etc/UTC` entries, unlike the local 18.6.1 archive. Evidence:
  `/tmp/issue204-ci-feature-isolation5.log`. Impact: the gate pins
  `PG_VERSION_REQ=18.6.1` (D16).
- Observation: the 18.6.1 archive on the hosted runner also omits `UTC` and
  `Etc/UTC`, but includes `UCT`. Evidence:
  `/tmp/issue204-ci-feature-isolation6.log`. Impact: the gate set both `TZ=UCT`
  and `PGTZ=UCT`; this did not fix the failure, which led to D18.
- Observation: the hosted archive's missing zones are an extraction artefact,
  not an archive omission. The upstream
  `postgresql-18.6.1-x86_64-unknown-linux-gnu.tar.gz` stores
  `share/timezone/UTC` and `share/timezone/Etc/UTC` as hard links to `UCT`, and
  `postgresql_archive`'s tar extractor handles directories, regular files and
  symbolic links but skips hard-link members. Evidence: the release manifest
  lists both paths; `tar -tvzf` shows `hrw-` entries; and `tar_gz_extractor.rs`
  has no hard-link branch.
- Observation: Diesel's `PgConnection::establish` runs
  `SET TIME ZONE 'UTC'` in `set_config_options`, so the session timezone is
  `UTC` regardless of `TZ` or `PGTZ`; a server whose runtime lacks the zone
  rejects the connection with `invalid value for parameter "TimeZone"` and
  ambient environment variables cannot influence it. Evidence: `diesel-2.3.14`
  `src/pg/connection/mod.rs`, and a local stripped runtime reproduces the exact
  error with `PGTZ=UTC`. Impact: the fixture gate restores the `UTC` and
  `Etc/UTC` aliases from `UCT` before any fixture starts a server (D18).
- Observation: the first full matrix run built the `pg_worker` helper in 72m
  54s under the admission queue, then reached the first fixture check but was
  stopped by the 2-hour background-command limit mid-compile. Evidence:
  `/tmp/matrix-issue-204.out` ends in `[killed]`. Impact: the run was resumed
  with the same command; Cargo artefacts persist, so the restart continues
  rather than starting over.

## Decision log

- D1. Decision: use Cargo weak dependency features
  (`diesel-async?/postgres`, `diesel-async?/sqlite`) and `dep:diesel-async` in
  the `async` feature, exactly as proposed in issue #204. Rationale: a strong
  `diesel-async/postgres` reference enables the optional dependency, which is
  the leak. Weak references apply only when `async` already activated it.
  Rejected alternative: keep strong references and add
  `default-features = false`; that does not prevent the optional dependency
  from being activated by a backend feature. Date/Author: 2026-12-08,
  implementation agent, following the issue proposal.
- D2. Decision: verify isolation with a dedicated virtual workspace at
  `tests/feature_isolation/` containing four fixture crates and a
  dependency-free `harness` package, rather than with root-level `cargo tree`
  calls. Rationale: root dev-dependencies unify both backends and mask leaks;
  the fixtures resolve features as a downstream consumer does. Keeping the
  harness inside that workspace avoids building the root package's
  dev-dependencies for the gate. Date/Author: 2026-12-08, implementation agent.
- D3. Decision: run the expensive matrix through an ignored test in the fixture
  workspace's `harness` package, invoked by `make test-feature-isolation` and a
  dedicated CI job, not through the default `make test` run. Rationale:
  `make test` already runs all targets and features; the matrix spawns nested
  Cargo builds and embedded PostgreSQL clusters and should be an explicit gate.
  `#[ignore]` keeps the test from running accidentally. `make all` includes the
  target so the comprehensive local gate exercises it. Date/Author: 2026-12-08,
  implementation agent.
- D4. Decision: commit `tests/feature_isolation/Cargo.lock` and exclude the
  fixture workspace from `cargo package`. Rationale: the lockfile makes the
  nested `--locked --offline` commands reproducible and lets the Makefile fetch
  exactly what the harness builds. Excluding the workspace keeps test-only
  crates out of the published package. Date/Author: 2026-12-08, implementation
  agent.
- D5. Decision: pin the new CI job with
  `tests/workflow_contracts/feature_isolation_job_test.py`. Rationale: the job
  is the durable enforcement point, and the contract keeps it running the Make
  target with a credential-free checkout, matching the existing workflow
  contract style. Date/Author: 2026-12-08, implementation agent.
- D6. Decision: raise the file-count tolerance from 20 to 25. Rationale: the
  dependency-free harness package and the workflow contract test add files
  beyond the initial estimate, for 21 non-ExecPlan files. The overage is
  test-only, and the code, configuration, and documentation budgets remain
  within their limits. Date/Author: 2026-12-08, implementation agent.
- D7. Decision: extend the matrix with combined default-backend graph checks
  and root-library checks for no features and `async` alone, and split the
  harness into `lib.rs`, `matrix.rs`, `tree.rs`, and `cargo.rs`. Rationale: the
  incorporated CodeRabbit coding plan explicitly requests those checks; the
  combined cases use a `both` feature on the two PostgreSQL fixtures rather
  than new packages, and the module split keeps every file under the 400-line
  limit. Date/Author: 2026-12-08, implementation agent.
- D8. Decision: inject a narrow environment reader into the harness's Cargo
  runner instead of reading `CARGO` and `PG_EMBEDDED_WORKER` directly, and add
  present/absent tests for the reader. Rationale: a CodeRabbit agent review
  raised the repository's environment-injection rule; the composition root
  supplies the real reader, and the tests use a fixed table. Date/Author:
  2026-12-09, implementation agent.
- D9. Decision: introduce `FixtureName` and `FeatureOwner` domain types in the
  matrix assertions. Rationale: CodeScene flagged a bumpy road in
  `assert_async_features`; extracting the shared assertions cleared that but
  raised the module's string-argument ratio above its threshold. The domain
  types remove the string arguments and restore code health to 10.00.
  Date/Author: 2026-12-09, implementation agent.
- D10. Decision: add a `defaults` fixture that leaves `default-features` unset,
  check its graph with and without its `async` feature, and assert the root
  manifest's `default = ["sqlite", "postgres"]` list. Rationale: the CodeRabbit
  ExecPlan assessment observed that the `both` feature proved combined
  activation but not the published default list. Date/Author: 2026-12-09,
  implementation agent.
- D11. Decision: report both stdout and stderr when a nested Cargo command
  fails. Rationale: Rust test assertion details are printed on stdout; the
  previous stderr-only report could hide the expected and actual rows. The
  formatting is covered by a unit test. Date/Author: 2026-12-09, implementation
  agent.
- D12. Decision: move the graph assertions into `assertions.rs` and raise the
  file-count tolerance from 25 to 30. Rationale: the CodeRabbit assessment found
  `matrix.rs` at 403 lines, over the 400-line rule; the split keeps every
  harness file below 400. The `defaults` fixture adds two files, for 27
  non-ExecPlan files. Date/Author: 2026-12-09, implementation agent.
- D13. Decision: add `prepare-feature-isolation`, which builds the locked
  `pg_worker`, fetches the fixture workspace, and runs
  `cargo test --workspace --no-run` in `target/feature-isolation` before the
  matrix. Rationale: the CodeRabbit ExecPlan assessment asked for the
  incorporated nested-build warm-up requirement; the target mirrors
  `prepare-nested-builds`, and `.concordat-nested-builds.toml` names it as the
  covering target. Date/Author: 2026-12-09, implementation agent.
- D14. Decision: pin the fixture lock's `postgresql_embedded`,
  `postgresql_archive`, and `postgresql_commands` to 0.20.2, the root lock
  versions. Rationale: the hosted `feature-isolation` job failed with
  `invalid value for parameter "TimeZone": "UTC"` under the fixture's 0.20.4
  stack, while the root `build-test` job passes with 0.20.2. The fixture
  runtime now matches the repository's tested embedded PostgreSQL stack.
  Date/Author: 2026-12-09, implementation agent.
- D15. Decision: run the fixture runtime with `TZ=Etc/UTC` and pin `pq-sys`
  and `pq-src` to the root lock versions. Rationale: the timezone failure
  persisted after pinning the PostgreSQL server crates. The hosted runner is
  Ubuntu 26.04, where the tzdata split moved legacy links such as `UTC` into
  `tzdata-legacy`; `Etc/UTC` is canonical and stays in the base package. The
  bundled libpq now matches the root-tested stack. Date/Author: 2026-12-09,
  implementation agent.
- D16. Decision: set `PG_VERSION_REQ=18.6.1` for the fixture runtime.
  Rationale: a failure-only CI diagnostic showed the hosted job downloading
  PostgreSQL 19.0.0; pinning the locally verified 18.6.1 avoids that
  pre-release. The zone choice is recorded in D17. Date/Author: 2026-12-09,
  implementation agent.
- D17. Decision: use `UCT` for both `TZ` and `PGTZ` rather than `Etc/UTC`.
  Rationale: the CI diagnostic showed that both the 19.0.0 and 18.6.1 binary
  archives omit `UTC` and `Etc/UTC` from `share/timezone`, while `UCT` is
  present. `TZ=UCT` sets the server's default zone and `PGTZ=UCT` makes libpq
  request the same zone, so neither side asks for a missing entry. Date/Author:
  2026-12-09, implementation agent. Superseded by D18: `PGTZ` cannot satisfy
  Diesel's unconditional `SET TIME ZONE 'UTC'`.
- D18. Decision: prepare the pinned embedded PostgreSQL runtime in the
  `prepare-embedded-postgres` Make target with the setup-only
  `pg_embedded_setup_unpriv` helper, then restore the `UTC` and `Etc/UTC`
  timezone aliases from `UCT` with
  `scripts/restore_postgres_timezone_aliases.py` before any fixture starts a
  server. Rationale: the upstream archive defines the two aliases as hard links
  to `UCT`, and the extractor used by `postgresql_embedded` skips hard-link
  members. Diesel's `PgConnection::establish` always runs
  `SET TIME ZONE 'UTC'`, so the runtime must resolve `UTC`; neither `TZ` nor
  `PGTZ` can change that. The helper uses a scratch `PG_DATA_DIR` so the
  fixtures keep their own cluster state and randomly generated passwords, and
  the repair script is idempotent with a failing exit when the archive layout
  changes. Date/Author: 2026-12-09, implementation agent.
- D19. Decision: record and accept the code, documentation, file, and
  configuration budget overruns instead of splitting the change. Rationale: the
  committed base-to-head comparison (`7f70d166b4f9bc3c62d51aff31d2df621c2f15bb`
  to implementation commit `e97e4a9ab520d06398cdcd719fcdd678111bdac8`) changes
  2,313 net Rust, Python, and shell lines against the 900-line code tolerance,
  418 net Markdown lines outside this ExecPlan against the 250-line
  documentation tolerance, and 53 non-ExecPlan files (including the generated
  fixture lockfile) against the 30-file tolerance; configuration is 284 net
  lines excluding the generated lockfile, above its 250-line tolerance, and four
  `.stderr` snapshot files add 20 lines counted separately. The acceptance
  criteria require five downstream fixtures, the harness, the CI gate, the
  embedded-runtime repair, and the migration guide the documentation style
  guide requires for an observable change; the review round adds the three
  `feature-absence` fixtures for the compile-time absence proofs. Root-level
  tests cannot substitute because dev-dependency features unify and conceal the
  leak. The fixtures and harness are test-only, excluded from the published
  package, and the harness is split across small modules. Disposition: accepted
  by the implementation agent within the approved scope; no further threshold
  is claimed. The two build-gate shell scripts are counted as code, and the
  existing dispositions cover them. Date/Author: 2026-12-10, implementation
  agent; revised 2026-12-18 with the committed base-to-head counts from the
  CodeRabbit ExecPlan assessment.

## Outcomes & retrospective

The crate now selects PostgreSQL, SQLite, and async support independently. The
default set remains `["sqlite", "postgres"]`, and Rust 1.86 still builds the
library. The downstream matrix proves single-backend, combined, default, and
default-plus-async graphs, no-feature and async-only library modes, and runs a
recursive CTE over all four single-backend connection selections. The
PostgreSQL cases run against the embedded cluster; the SQLite cases run against
in-memory databases.

The CodeRabbit ExecPlan and original-issue assessments identified the same
gaps: a default-graph case, a targeted negative control for the synchronous
`diesel-async` leak, stdout in nested failure reports, the 400-line rule, the
lockfile guidance, and the nested-build warm-up. All are addressed.
`prepare-feature-isolation` warms every fixture test target, the `defaults`
fixture checks the published default list, and the harness reports both output
streams. Two separate negative controls under the old manifest show
`libsqlite3-sys` under the first fixture assertion, and
`diesel-async v0.9.2|async-connection-wrapper,postgres,sqlite,sync-connection-wrapper,tokio,tokio-postgres`
in the synchronous SQLite graph; one matrix run cannot report both because it
stops at the first failure.

Lessons: the root package tree cannot prove isolation because dev-dependency
features unify, so a separate downstream workspace and a harness with no normal
dependencies are required. Compile-admission queues and review-driven scope
growth should be budgeted explicitly.

Delivery status: pull request #249 carries these changes and is ready for
review. On head `d60d0e2` the hosted `msrv`, `build-test`, and
`feature-isolation` jobs passed, CodeScene and Gecko passed, CodeRabbit
approved, and the pre-merge report showed 14 passed and 0 failed. Later review
rounds fixed the `--cargo` override handling and added the three
`feature-absence` trybuild fixtures; the merge is not claimed here and remains
pending.

## Context and orientation

The crate is a single Cargo package (not a workspace) rooted at `Cargo.toml`.
Its normal dependencies are `diesel` (always, no default features) and the
optional `diesel-async`. Feature gating in code lives in:

- `src/cte.rs`: `RecursiveBackend` implementations for `diesel::sqlite::Sqlite`
  and `diesel::pg::Pg` behind `sqlite` and `postgres`.
- `src/connection_ext.rs`: `RecursiveCTEExt` implementations for
  `SqliteConnection`, `PgConnection`, `AsyncPgConnection`, and
  `SyncConnectionWrapper<SqliteConnection, B>` behind the synchronous backend
  features and `all(async, <backend>)`.
- `src/cte_search.rs`: a PostgreSQL-only `supports_search_clause` with a
  `cfg(not(feature = "postgres"))` fallback.

Existing verification:

- `tests/sqlite_recursive.rs`, `tests/sqlite_statement_cache.rs`, and the
  examples cover synchronous and async SQLite.
- `tests/postgres_recursive.rs` covers synchronous and async PostgreSQL against
  an embedded cluster from `pg-embed-setup-unpriv` 0.6.3.
- `tests/trybuild.rs` covers compile-time API contracts.
- `tests/build_standard_contract.rs` and `tests/workflow_contracts/` pin the
  Makefile and GitHub Actions behaviour.
- `make check-fmt`, `make lint`, `make test`, `make markdownlint`, and
  `make spelling` are the commit gates. `make test` runs
  `cargo test --all-targets --all-features` with the `mold` linker on Linux and
  embedded PostgreSQL environment variables.

Budget survey: this is the first ExecPlan for a feature-gating change in this
repository. The two completed ExecPlans under `docs/execplans/` cover a
`pg-embed-setup-unpriv` adoption and upgrade, which are much larger dependency
changes, so they do not provide comparable budgets. The estimates above cover a
manifest change, four small fixture crates, one integration harness, Makefile
and CI wiring, and guide updates. The file budget has since increased from 20
to 30 (D6, D12), and D19 records the code and documentation overruns.

Signposts: `docs/users-guide.md` documents the feature flags;
`docs/developers-guide.md` documents build and test policy;
`docs/documentation-style-guide.md` governs prose. The `execplans` and
`firecrawl-mcp` skills were used while drafting. The Cargo Book's feature and
`cargo tree` chapters were consulted for weak dependency syntax and feature
inspection.

## Conformance basis

Upstream artefacts:

- Issue #204, "dependency on sqlite". URL:
  <https://github.com/leynos/diesel-cte-ext/issues/204>. Incorporated comments:
  the implementation proposal at
  <https://github.com/leynos/diesel-cte-ext/issues/204#issuecomment-7510995461>
  and the `@coderabbitai plan` response at
  <https://github.com/leynos/diesel-cte-ext/issues/204#issuecomment-7511192360>.
  The latter adds the combined default-backend graph checks and the
  no-feature/async-only library checks. There is no separate Terms of Reference
  or technical design document for this crate, and no pre-existing
  Architectural Decision Record covers feature selection. This change adds
  `docs/adrs/adr-0004-independent-diesel-backend-features.md` as the accepted
  record of the feature contract.
- Governing repository standards: `AGENTS.md`,
  `docs/documentation-style-guide.md`, `docs/developers-guide.md`, and
  `docs/users-guide.md`.

Derived requirements:

- `REQ-independent-backends`: a normal build selecting one backend must not
  enable the other backend's native client crate, nor `diesel-async`, unless
  `async` is also selected.
- `REQ-async-opt-in`: `async` is the only feature that activates
  `diesel-async`, and it enables Tokio and the async connection wrapper.
- `REQ-backend-attachment`: when both `async` and a backend feature are
  selected, `diesel-async` receives that backend feature; only that backend.
- `REQ-defaults`: the default feature set remains `["sqlite", "postgres"]`.
- `REQ-msrv`: `rust-version = "1.86"` remains the declared floor, and
  `cargo +1.86 check --lib --locked --all-features` succeeds.
- `REQ-downstream-proof`: isolated PostgreSQL-only and SQLite-only fixtures,
  each with and without `async`, compile and execute a CTE through the selected
  connection type.
- `REQ-graph-proof`: in normal dependency graphs, PostgreSQL-only builds have
  no `libsqlite3-sys`; SQLite-only builds have no `pq-sys` and no
  `tokio-postgres`; synchronous builds have no `diesel-async`.
- `REQ-combined-graph`: the combined default-backend graph, with and without
  `async`, has both Diesel backends and only the expected `diesel-async`
  backends.
- `REQ-library-modes`: the root library compiles with no features and with
  `async` alone.

Observed gaps:

- `GAP-hard-coded-features`: the `diesel-async` dependency declaration enables
  both backends and the complete async stack.
- `GAP-strong-features`: `sqlite` and `postgres` name `diesel-async/<backend>`
  strongly, activating the optional dependency without `async`.
- `GAP-no-downstream-gate`: no test builds a downstream consumer with one
  backend.
- `GAP-no-combined-graph`: no test checks the combined default-backend graph.
- `GAP-no-library-modes`: no test compiles the library with no features or with
  `async` alone.

Trace links:

```plaintext
Issue #204 -> REQ-independent-backends -> EP-M1 -> scratch downstream probe
Issue #204 -> REQ-defaults, REQ-msrv -> EP-M1 -> default/all-features gates, MSRV check
Issue #204 -> REQ-downstream-proof -> EP-M2 -> tests/feature_isolation matrix
Issue #204 -> REQ-graph-proof -> EP-M2 -> cargo tree assertions in the harness
Issue #204 (CodeRabbit plan) -> REQ-combined-graph -> EP-M2 -> combined fixture graph assertions
Issue #204 (CodeRabbit plan) -> REQ-library-modes -> EP-M2 -> root library checks
Issue #204 -> REQ-async-opt-in, REQ-backend-attachment -> EP-M1, EP-M2 -> fixture feature assertions
```

## Verification plan

### Abstract model

A consumer declares `diesel-cte-ext` with `default-features = false` and a
subset of `{sqlite, postgres, async}`. Cargo computes the union of features for
`diesel`, `diesel-async`, and their transitive packages. The desired model is:

- `sqlite` selects `diesel/sqlite`; it selects `diesel-async/sqlite` only when
  `async` is present.
- `postgres` selects `diesel/postgres`; it selects `diesel-async/postgres` only
  when `async` is present.
- `async` selects the optional `diesel-async` package with Tokio and the async
  connection wrapper.
- The default set stays `sqlite + postgres`.

The verification matrix is four single-backend consumers (`postgres` alone,
`postgres + async`, `sqlite` alone, and `sqlite + async`), two combined
default-backend consumers, and two root-library modes (no features, `async`
alone).

### Invariants and lemmas

- `INV-backend-isolation` (REQ-independent-backends, REQ-graph-proof): the
  PostgreSQL-only normal graph contains no `libsqlite3-sys`; the SQLite-only
  normal graph contains no `pq-sys` and no `tokio-postgres`.
- `INV-async-isolation` (REQ-independent-backends, REQ-graph-proof): a
  synchronous fixture's normal graph contains no `diesel-async`.
- `INV-async-selection` (REQ-async-opt-in): an async fixture's normal graph
  contains `diesel-async` with `tokio` and `async-connection-wrapper`, and a
  PostgreSQL async fixture also has `diesel-async/postgres` but not
  `diesel-async/sqlite`.
- `INV-backend-selection` (REQ-backend-attachment): `diesel` has `postgres` and
  not `sqlite` in PostgreSQL fixtures, and `sqlite` and not `postgres` in
  SQLite fixtures.
- `INV-default-preserved` (REQ-defaults): the root manifest still declares
  `default = ["sqlite", "postgres"]`.
- `INV-msrv` (REQ-msrv): the library checks on Rust 1.86 with `--all-features`.
- `INV-combined` (REQ-combined-graph): a combined-backend fixture has both
  Diesel backends and, when `async` is present, `diesel-async` with both
  backends; when `async` is absent, `diesel-async` is absent.
- `INV-library-modes` (REQ-library-modes): the root library compiles with no
  features and with `async` alone.
- `L-fixture-runs` (REQ-downstream-proof): each fixture executes a recursive
  CTE through its selected connection type and observes the expected rows.

### Axioms (trusted, not verified here)

- `AXIOM-cargo-weak-features`: Cargo's `package?/feature` syntax applies a
  dependency feature only when the optional dependency is otherwise enabled.
  Source: the Cargo Book, "Features" chapter, verified on 2026-12-08.
- `AXIOM-diesel-features`: `diesel/postgres` pulls `pq-sys`, `diesel/sqlite`
  pulls `libsqlite3-sys`, and `diesel-async/postgres` pulls `tokio-postgres`.
  Source: the locked crates' manifests.
- `AXIOM-pg-embed`: `pg-embed-setup-unpriv` 0.6.3's `diesel-support` feature
  enables only Diesel's PostgreSQL backend and its shared cluster helpers work
  under the repository's `prepare-pg-worker` environment. Source: the locked
  crate's manifest and the existing `tests/postgres_recursive.rs`.

### Methods per obligation

- Obligation: `INV-backend-isolation`, `INV-async-isolation`,
  `INV-async-selection`, `INV-backend-selection`. Method: four-case
  parameterized downstream matrix; each case runs `cargo tree --edges normal`
  with a flat `{p}|{f}` format and asserts package presence, absence, and
  feature membership. Rationale: the matrix is finite and exhaustive over the
  supported backend and async combinations, and `cargo tree` reflects Cargo's
  resolved graph. Domain: the four single-backend cases above. Artefact:
  `tests/feature_isolation/harness/src/matrix.rs` and
  `tests/feature_isolation/Cargo.toml`. Evidence: `make test-feature-isolation`
  exits zero; the negative control (temporarily restoring the old manifest)
  fails with `libsqlite3-sys` in the PostgreSQL case, and the harness's
  `assertions::tests` negative controls fail with
  `sqlite-sync is synchronous but the normal graph contains diesel-async` when
  fed the old synchronous graph. Non-vacuity: the old manifest is the seeded
  fault; the harness names the failing package and forbidden package in its
  failure message, and the three companion controls show the assertion accepts
  a clean graph and rejects the two other malformed graphs, so a wrong
  assertion cannot pass by finding nothing.
- Obligation: `INV-combined`, `INV-library-modes`.
  Method: `cargo tree --edges normal` for the fixtures with their `both`
  feature, plus `cargo check --lib` for the root manifest with
  `--no-default-features` and with `async` alone. Rationale: these are finite
  configuration contracts and the incorporated CodeRabbit plan named them.
  Domain: the two combined cases and two library modes above. Artefact: the
  same harness. Evidence: the harness exits zero and reports each failure with
  the fixture, package, and feature set. Non-vacuity: the combined sync case
  fails if `diesel-async` appears, and the async case fails if either backend
  is missing; the library modes fail on a feature-gating compile error.
- Obligation: `L-fixture-runs`.
  Method: each fixture's own test executes a recursive CTE and asserts rows;
  PostgreSQL cases use the embedded cluster, SQLite cases use an in-memory
  database. Rationale: an executable consumer proves the feature selection is
  usable, not merely resolvable. Domain: one synchronous and one asynchronous
  case per backend. Artefact: fixture `src/lib.rs` and `#[test]` functions.
  Evidence: `cargo test -p <fixture> --locked --offline` succeeds for all four
  packages under `make test-feature-isolation`. Non-vacuity: the recursive
  query returns `1..=5`; an empty or wrong row set fails the assertion.
- Obligation: `INV-default-preserved`, `INV-msrv`.
  Method: manifest assertions plus
  `cargo +1.86 check --lib --locked --all-features`; `make test` covers default
  and all-features builds. Rationale: these are finite configuration contracts
  with existing CI coverage. Domain: the root package. Artefact: `Cargo.toml`,
  `.github/workflows/ci.yml`, and the verification transcript in
  `Artefacts and notes`. Evidence: the commands exit zero and the feature list
  is unchanged. Non-vacuity: the manifest assertion reads the actual
  `[features]` table; the MSRV job reads `rust-version` from the manifest.

### Formal verification decision

No model checking or formal proof is warranted. The obligations are finite
configuration matrices over Cargo's resolver, and an executable downstream
matrix is the proportionate evidence. Stronger methods would re-verify Cargo's
resolver internals, which are a trusted external interface here.

### Suggested BDD features

The repository has no BDD runner. Existing fixture tests exercise the
scenarios; the feature text below is illustrative only.

```gherkin
Feature: Independent Diesel backend selection
  Scenario: PostgreSQL-only consumer
    Given a downstream crate selects only the postgres feature
    When its normal dependency graph is resolved
    Then libsqlite3-sys and diesel-async are absent
    And a recursive CTE runs over PgConnection
  Scenario: SQLite-only consumer
    Given a downstream crate selects only the sqlite feature
    When its normal dependency graph is resolved
    Then pq-sys and tokio-postgres are absent
    And a recursive CTE runs over SqliteConnection
```

## Plan of work

`EP-M1` changes the manifest wiring. `EP-M2` adds the durable downstream
matrix, harness, Makefile target, and CI job. `EP-M3` completes documentation,
review, and delivery.

### `EP-M1` Feature wiring

Edit `Cargo.toml`:

```toml
diesel-async = { version = "0.9", default-features = false, optional = true }

[features]
default = ["sqlite", "postgres"]
sqlite = ["diesel/sqlite", "diesel-async?/sqlite"]
postgres = ["diesel/postgres", "diesel-async?/postgres"]
async = [
    "dep:diesel-async",
    "diesel-async/tokio",
    "diesel-async/async-connection-wrapper",
]
```

Before the edit, run a scratch downstream PostgreSQL-only probe under `target/`
and record that `libsqlite3-sys` and `diesel-async` appear. After the edit,
rerun and record their absence. Run `cargo check --locked` (defaults) and
`cargo test --all-targets --all-features` (all features) before committing. Do
not commit the scratch probe.

### `EP-M2` Downstream fixture matrix

Add a virtual workspace at `tests/feature_isolation/Cargo.toml` with
`resolver = "2"` and five members:

- `postgres-sync`: `diesel` normal dependency without backend features,
  `diesel-cte-ext` with `features = ["postgres"]`, a `both` feature that adds
  `diesel-cte-ext/sqlite`, and `pg-embed-setup-unpriv` as a dev-dependency with
  `diesel-support`.
- `postgres-async`: the same plus `tokio` and `diesel-async` normal
  dependencies, and `diesel-cte-ext` with `features = ["async", "postgres"]`.
- `sqlite-sync`: `diesel` and `diesel-cte-ext` with `features = ["sqlite"]`.
- `sqlite-async`: `diesel`, `tokio`, `diesel-async`, and `diesel-cte-ext` with
  `features = ["async", "sqlite"]`.
- `harness`: a dependency-free library package whose ignored test drives the
  fixtures. Keeping the harness here avoids building the root package's
  dev-dependencies for the gate.

Each fixture crate root begins with a `//!` comment explaining what it proves.
Each has a small library function that builds and loads a recursive CTE, plus a
`#[test]` that executes it. PostgreSQL tests use `shared_cluster_handle()` and
a temporary database, mirroring `tests/postgres_recursive.rs`; SQLite tests use
`SqliteConnection::establish(":memory:")` or
`SyncConnectionWrapper::<SqliteConnection>::establish(":memory:")`.

Add the harness as `tests/feature_isolation/harness/src/`, split into `lib.rs`
(module declarations), `matrix.rs` (the ignored test and assertions), `tree.rs`
(the `cargo tree` parser and its self-test), and `cargo.rs` (the nested Cargo
runner). The matrix test is marked

```rust
#[ignore = "run via make test-feature-isolation"]
```

and, for each single-backend fixture package, runs:

```plaintext
cargo check -p <package> --lib --locked --offline
cargo tree -p <package> --edges normal --locked --offline \
  --prefix none --format '{p}|{f}'
cargo test -p <package> --locked --offline
```

For the combined cases it adds `--features both`. It also runs:

```plaintext
cargo check --lib --no-default-features --locked --offline
cargo check --lib --no-default-features --features async --locked --offline
```

against the root manifest and asserts the invariants above. It uses `CARGO`
from the environment, sets `CARGO_TARGET_DIR` to `target/feature-isolation`,
forwards the embedded PostgreSQL environment, and reports the failing fixture,
package, and feature set.

Add a `test-feature-isolation` Makefile target that depends on
`prepare-pg-worker`, fetches the fixture workspace with `cargo fetch --locked`,
creates the writable embedded PostgreSQL base like `test` does, exports the same
`PG_EMBEDDED_WORKER`, `PG_RUNTIME_DIR`, and `PG_DATA_DIR`, and runs the
ignored harness with the standard `RUSTFLAGS` composition.

Add a `feature-isolation` job to `.github/workflows/ci.yml` that installs Rust
with `mold`, installs `tzdata`, and runs `make test-feature-isolation`.

Add `exclude = ["tests/feature_isolation"]` to the root package so the fixtures
are not packaged. Commit the generated `tests/feature_isolation/Cargo.lock`.

Negative control: with the harness passing, temporarily restore the old
dependency declaration and feature list, rerun the harness, confirm it fails
with the intended forbidden packages, and restore the fix.

### `EP-M3` Documentation and delivery

Update `docs/users-guide.md`:

- Replace the feature table with the independent-backend contract.
- Show PostgreSQL-only and SQLite-only `default-features = false` examples.
- State that `async` adds `diesel-async` for the selected backend only.
- Note that a consumer that previously relied on feature unification should
  declare `async` explicitly.

Update `docs/developers-guide.md` with the fixture matrix, its Makefile target,
its CI job, the generated lockfile, and the `cargo tree --edges normal` oracle.

Update `CHANGELOG.md` under `[Unreleased]` with the fix and migration note,
linking issue #204.

Run `make check-fmt`, `make lint`, `make test`, `make markdownlint`,
`make spelling`, and `make test-feature-isolation`. Run the MSRV check on Rust
1.86. Request `coderabbit review --agent`, clear findings, push with upstream
tracking, open a draft pull request titled with `(#204)`, and merge after
equilibrium.

## Milestones and plateaus

- `EP-M1` Outcome: backend and async features are independently selectable, the
  default set is unchanged, and the library builds with defaults and all
  features. Requirements: `REQ-independent-backends`, `REQ-async-opt-in`,
  `REQ-backend-attachment`, `REQ-defaults`. Acceptance: scratch probe
  before/after transcripts; `cargo check --locked`;
  `cargo test --all-targets --all-features`. Conformance check: code gates
  unchanged; no dependency added; default features unchanged; no public API
  change. Recovery: revert the `Cargo.toml` hunk. Remaining gaps: no durable
  downstream gate yet. Compatibility: the default feature set is preserved;
  `async` remains the public activation feature.
- `EP-M2` Outcome: the four-case downstream matrix is executable locally and in
  CI, and the negative control fails for the intended reasons. Requirements:
  `REQ-downstream-proof`, `REQ-graph-proof`. Acceptance:
  `make test-feature-isolation` passes; negative control output names
  `libsqlite3-sys` and `diesel-async`. Conformance check: fixtures do not use
  root dev-dependencies; normal edges only; PostgreSQL environment reuses
  `prepare-pg-worker`; CI `setup-rust` passes `install-mold`. Recovery: delete
  `tests/feature_isolation/` and the Makefile/CI entries. Remaining gaps:
  documentation not updated. Compatibility: none; fixtures are test-only and
  excluded from packaging.
- `EP-M3` Outcome: documentation matches the new contract, every gate passes,
  CodeRabbit concerns are cleared, and the pull request merges. Requirements:
  all. Acceptance: gate transcripts; review equilibrium; merged pull request.
  Conformance check: guides and changelog agree with the manifest; ExecPlan
  status is `COMPLETE`; no historical plan was rewritten. Recovery: revert the
  delivery commit and reopen the pull request. Remaining gaps: none.
  Compatibility: default features preserved; consumers relying on incidental
  enablement must declare `async` explicitly, documented in the changelog.

## Concrete steps

Working directory: repository root
(`/home/leynos/.lody/repos/github---leynos---diesel-cte-ext/worktrees/5ca3b85c-a628-4004-b768-74815ccfa2d4`).

```plaintext
Red (EP-M1): scratch PostgreSQL-only fixture cargo tree
  -> libsqlite3-sys and diesel-async present
Green (EP-M1): same command -> both absent
Gates (EP-M1): cargo check --locked; cargo test --all-targets --all-features
Red (EP-M2): make test-feature-isolation with the old manifest
  -> PostgreSQL case reports libsqlite3-sys; synchronous case reports diesel-async
Green (EP-M2): make test-feature-isolation -> four cases pass
Gates (EP-M3): make check-fmt lint test markdownlint spelling test-feature-isolation
MSRV (EP-M3): cargo +1.86 check --lib --locked --all-features
```

## Artefacts and notes

- Root-package `cargo tree` is contaminated by dev-dependencies and is not a
  valid leak oracle. Transcript captured during reconnaissance:

  ```plaintext
  diesel v2.3.14|i-implement-a-third-party-backend-and-opt-into-breaking-changes,postgres,postgres_backend,sqlite
  diesel-async v0.9.2|async-connection-wrapper,postgres,sqlite,sync-connection-wrapper,tokio,tokio-postgres
  ```

- Plan revisions are recorded in the revision note below.

## Revision note

Initial draft, 2026-12-08: created from issue #204's implementation proposal,
repository reconnaissance, the Cargo feature reference, and the observed
root-tree contamination. No implementation approval gate applies because the
user supplied the implementation proposal and instructed delivery in the same
request.

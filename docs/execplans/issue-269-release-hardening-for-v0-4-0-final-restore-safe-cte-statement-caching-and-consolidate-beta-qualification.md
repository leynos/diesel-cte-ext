# Release hardening for v0.4.0 final

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & Discoveries`, `Decision log`,
and `Outcomes & Retrospective` are updated as work proceeds.

Status: IN PROGRESS

## Purpose / big picture

`diesel-cte-ext` 0.4.0-beta1 was adopted downstream by MXD with no production
CTE call-site changes. The adoption exposed one narrow correctness-and-caching
correction and an opportunity to keep the strongest downstream regression
coverage upstream. This plan restores Diesel's normal prepared-statement
caching for cacheable `WithCte` fragments while keeping both CTE builders'
non-static query identity, ports the downstream typed-projection regressions
into the extension's own embedded PostgreSQL suite, captures the SQLite linkage
findings in the migration guide, and qualifies the exact v0.4.0 final release
candidate with an extended packaged-consumer matrix.

The observable outcome is that:

- a typed, cacheable `WithCte` query executed repeatedly on one connection
  reports a `CacheQuery` instrumentation event through Diesel's public
  instrumentation, proving the statement is cached rather than bypassing the
  cache as beta1 does;
- the beta1 blanket `unsafe_to_cache_prepared()` call in
  `WithCte::walk_ast` is removed, while a constituent `sql::<T>()` fragment
  still disables caching and executes correctly;
- alternating typed CTE projections and PostgreSQL bind-type distinctions are
  covered on synchronous and asynchronous connections;
- `make test-packaged-consumer` qualifies five fresh resolver-2 consumers
  (system SQLite, bundled SQLite, PostgreSQL, SQLite plus `async`, PostgreSQL
  plus `async`) against one exact candidate archive;
- the migration guide, user guide, developer guide, release notes, changelog
  and README describe v0.4.0 final, Diesel 2.4 / `diesel-async` 0.10, the
  explicit `async` feature, independent backend selection, the Rust 1.88 MSRV
  and the SQLite static-linkage troubleshooting;
- a focused release-hardening pull request carries the change and a draft PR is
  opened; publication remains a separate owner-authorized action.

## Constraints

- Follow `AGENTS.md`, `rust-router`, `rust-unit-testing`, `proptest`,
  `python-router` and `hexagonal-architecture` guidance.
- Keep the public CTE API unchanged. No new public type, function, feature or
  dependency is added.
- Keep `WithCte` and `WithRecursive` reporting `QueryId = ()` and
  `HAS_STATIC_QUERY_ID = false`. Do not reintroduce type-based caching for
  runtime-dependent SQL.
- Do not invent a statement cache or a custom cache key in the extension. Rely
  on Diesel's `StatementCacheKey::Sql { sql, bind_types }` contract.
- Preserve `unsafe_to_cache_prepared()` propagation from constituent fragments.
- Use Diesel's public instrumentation only, in tests. Register it before async
  work and use the wrapper's delegated `set_instrumentation`.
- Use real connections in tests: synchronous SQLite and PostgreSQL and the
  asynchronous `SyncConnectionWrapper<SqliteConnection>` and
  `AsyncPgConnection`. Keep inherently uncacheable raw-SQL rendering tests
  separate from prepared-statement cache tests.
- Keep every source file at or below 400 lines; split support modules and
  provide module-level `//!` docs and custom assertion diagnostics.
- Do not mutate process-wide environment or working directory in tests.
  `clippy.toml` forbids `std::env::set_var`, `remove_var` and `set_current_dir`.
- Do not edit `typos.toml` by hand; put narrow exceptions in
  `typos.local.toml`.
- Do not write tags, registry state or publication state. Do not modify the
  publication workflow. Publication remains separate owner action.
- Run formatting, format checks, lint and tests sequentially for this worktree.
  Do not run concurrent Cargo gates in the same worktree. Log bulky output under
  `/tmp`.
- Delegate full commit-gate runs to `scrutineer` where practical; do not end the
  turn until the PR is merged or an intractable impasse is reached.
- Use `coderabbit review --agent` after each major milestone and clear findings
  before moving on.
- Keep historical material (completed ExecPlans, prerelease notes,
  ADR-0004's original requirements text) intact. Amend ADRs rather than
  rewriting their accepted decisions.
- No performance claims from shared-host timings.

## Tolerances (exception triggers)

- Public API: any required public API change stops the work for review.
- Caching contract: if execution evidence shows a backend-specific limitation
  that makes removing the blanket opt-out unsafe, retain only the needed
  restriction and document the evidence; do not force the removal.
- Packaged consumer matrix: if the async PostgreSQL consumer cannot run against
  an embedded cluster within the existing scripts without new external
  services, record the evidence and keep the PostgreSQL execution probe
  compiling and rendering unless a disposable PostgreSQL service is available.
  Decision (2027-01-01): the supplied coding plan requires both packaged
  PostgreSQL fixtures to execute against a provisioned, health-checked service
  named by `PACKAGED_CONSUMER_POSTGRES_URL`; the CodeRabbit plan supersedes the
  earlier compile-and-render fallback, so a missing or unreachable service
  fails the gate.
- PostgreSQL tests: if new embedded PostgreSQL tests fail for the same reason
  after three corrective attempts, stop and document the evidence.
- Build admission: a gate queued behind compile admission is not hung; wait
  rather than cancelling, retrying or starting another build.
- CodeRabbit rate limit: sleep with `vsleep` for `$(shuf -i 45-90 -n 1)`
  minutes and retry.

## Risks

- Risk: removing `unsafe_to_cache_prepared()` could reintroduce the
  bind-type mismatch that motivated it. Mitigation: the PostgreSQL bind-type
  test and the alternating projection tests discriminate against both a static
  query ID and a shared SQL-only key.
- Risk: the `CacheQuery` instrumentation event fires on cache insertion, so a
  repeat execution would not emit a second event. Mitigation: the reuse test
  observes one event across two executions and confirms the repeated rows,
  rather than counting events per execution.
- Risk: the packaged-consumer async PostgreSQL fixture needs a server.
  Mitigation: the CI job provisions a digest-pinned `postgres:17-alpine`
  health-checked service container and passes `PACKAGED_CONSUMER_POSTGRES_URL`
  only to the qualification step; locally, run a disposable server on a unique
  port and set the same variable.
- Risk: regenerating `tests/feature_isolation/Cargo.lock` after the version
  bump can drift unrelated transitive versions. Mitigation: regenerate with
  locked root dependencies and inspect the diff; update only the package
  version where possible.
- Risk: local workflow-contract suite has a known host-only failure in
  `build_footprint_test.py` under the host `build-limits-rustc` wrapper.
  Mitigation: record it separately and rely on GitHub Actions for that case.
- Risk: shared-host compile queue slows gates. Mitigation: allow generous
  timeouts; keep gates sequential.

## Progress

- [x] (2027-01-01) Renamed the branch to the issue branch, pushed it over SSH,
  set the Lody session title and commented the Lody session link on issue #269.

  ```text
  issue-269-release-hardening-for-v0-4-0-final-restore-safe-cte-statement-caching-and-consolidate-beta-qualification
  ```

- [x] (2027-01-01) Inspected Diesel 2.4.1 and `diesel-async` 0.10.1 sources:
  `StatementCacheKey::Sql { sql, bind_types }` is populated by `for_source` in
  both synchronous PostgreSQL and `diesel-async` PostgreSQL paths; SQLite
  passes an empty `bind_types`; `CacheQuery` is emitted when a statement is
  inserted into the cache. The beta1 blanket opt-out therefore bypasses caching
  unnecessarily for cacheable fragments.
- [x] (2027-01-01) Read MXD's PostgreSQL and SQLite statement-cache tests and
  postmortem at the referenced revision for porting and migration guidance.
- [x] (2027-01-01) Milestone M1 implemented: removed the blanket
  `unsafe_to_cache_prepared()` from `WithCte::walk_ast`, documented Diesel's
  `StatementCacheKey::Sql { sql, bind_types }` contract, and added SQLite
  sync/async cache-reuse, raw-SQL bypass, PostgreSQL projection alternation,
  PostgreSQL identical-SQL distinct-bind-type, and PostgreSQL/async bind-type
  tests. Red control: beta1 recorded 0 `CacheQuery` events; green records 1
  insertion for two executions. `make test-postgres` passed 24 tests;
  `cargo test --locked --no-default-features --features sqlite,async --test
  sqlite_statement_cache`
  passed 7 tests.
- [x] (2027-01-01) Milestone M1 commit gates passed sequentially:
      `make check-fmt` (clean), `make lint` (passed; only the pre-existing
      `whitaker --all` legacy command note), and `make test` (all targets
      passed, including
      the trybuild UI suite). Logs are `/tmp/check-fmt-issue-269-...out`,
      `/tmp/lint2-issue-269-...out`, and `/tmp/test-issue-269-...out`.
- [x] (2027-01-01) Milestone M2 implemented:
  - Ported MXD's PostgreSQL typed-projection regression as:

    ```text
    statement_cache::typed_with_cte_projections_honour_runtime_column_lists_on_postgres
    ```

    in `tests/postgres_recursive_support/statement_cache.rs`, exercising the
    A/B/A/B runtime column lists through the real typed Diesel DSL and shared
    projection helpers.
  - Added shared strategy module `tests/statement_cache_support/projection.rs`
    (forward/swapped columns, explicit expected projection, bounded sequence
    strategy) and seeded bounded `proptest` properties:
    `tests/statement_cache_support/sqlite_properties.rs` (`cases: 24`, seed
    `0x905`, up to 8 steps, shared in-memory URI fresh-connection oracle,
    cache-insertion and query-start assertions) and
    `tests/postgres_recursive_support/statement_cache_properties.rs`
    (`cases: 16`, seed `0x905`, up to 6 steps, template-cloned database with a
    fresh connection oracle per step).
  - Kept recursive, UNION/UNION ALL, SEARCH, feature-isolation and async tests
    intact; both property tests are fixed-seed, bounded and shrinkable.
  - Raised the embedded cluster connection limit through
    `fixtures::injected_env_with([("PG_MAX_CONNECTIONS", Some("100"))])` in a
    single `shared_cluster()` helper after the default 20-connection cluster
    exhausted during parallel `make test` with the added PostgreSQL tests.
  - Focused results: SQLite cache test 8 passed (including the property);
    PostgreSQL lane 25 passed, repeated three times in default parallel mode
    after the connection-limit fix.
  - M2 commit gates passed sequentially: `make check-fmt`, `make lint`
    (passed; only the pre-existing legacy `whitaker --all` note), and full
    `make test` after the connection-limit fix.
- [x] (2027-01-01) Milestone M3 implemented:
  - Updated `docs/v0-4-0-migration-guide.md` to v0.4.0 final, added the SQLite
    linkage troubleshooting subsection (system vs bundled, `libsqlite3-sys` /
    `pkg-config` observed behaviour, `SQLITE3_NO_PKG_CONFIG=1` with
    `SQLITE3_LIB_DIR` and `SQLITE3_STATIC=1`, verification with `ldd` /
    `readelf` / build-script output, and RUSTSEC-2026-0459 bundled-copy advisory
    scope), and updated the migration examples to `=0.4.0`.
  - Updated `README.md`, `docs/users-guide.md`, `docs/developers-guide.md`
    (including the prepared-statement caching contract, ADR 0008 reference and
    raised-cluster connection-limit helper), `docs/releasing-crates.md`,
    `CHANGELOG.md` (`[0.4.0]` preserving `[0.4.0-beta1]`), and added
    `docs/releases/v0.4.0.md`.
  - Added `docs/adrs/adr-0008-delegate-prepared-statement-cacheability.md` for
    the runtime-cacheability decision without rewriting ADR-0004 / ADR-0006.
  - Fast gates passed: `make check-fmt` (after `mdtablefix` wrapping),
    `make markdownlint` (0 issues), `make spelling`, `make nixie`.
  - `make test-documentation-contracts` passed: 21 maintained examples
    validated, generated workspace and consumer examples built offline, and
    the documentation-contracts test target reported 10 passed.
  - Version metadata (`Cargo.toml`, `Cargo.lock`,
    `tests/feature_isolation/Cargo.lock`
    and the three packaged-consumer template exact requirements) is bumped to
    `0.4.0` in the same working tree so the live dependency examples match the
    final version.
  - CodeRabbit M3 review reported five minor documentation findings. All were
    resolved: release notes now distinguish SQLite execution from the
    PostgreSQL compile/render probe and name `make test-postgres` for live
    PostgreSQL; the unsupported async qualification and run-specific resolved
    versions were removed until M4 adds those consumers; the SQLite
    troubleshooting section now records the `LIBSQLITE3_SYS_USE_PKG_CONFIG=1`
    override precedence and treats build-script output as authoritative; and
    second-person phrasing was removed from the troubleshooting and common
    error text.
- [x] (2027-01-01) Milestone M4 implemented:
  - Added `tests/packaged_consumer/sqlite-async` and
    `tests/packaged_consumer/postgres-async` resolver-2 templates with no
    lockfile, `diesel` and `diesel-async` default features disabled, exact
    `=0.4.0` extension requirement, and extension features `["sqlite","async"]`
    or `["postgres","async"]`. Each executes a recursive CTE through
    `SyncConnectionWrapper<SqliteConnection>` or `AsyncPgConnection`.
  - Promoted `postgres-baseline` to execute the recursive CTE live through
    `PgConnection` against `PACKAGED_CONSUMER_POSTGRES_URL`; a missing URL,
    connection failure, failed test, skipped test, or missing named `ok` fails
    the gate before/after Cargo execution.
  - Split the gate into `packaged_consumer_graphs.py` (tree parsing and
    verification) and `packaged_consumer_cargo.py` (`CargoRunner` plus bounded
    log writing) so each file stays below 400 lines. The graph verifier now
    requires one Diesel 2.4.x with only the backend, one `diesel-async` 0.10.x
    with the matching backend plus `tokio` (and `tokio-postgres` for async
    PostgreSQL), rejects the other backend's packages in every single-backend
    graph, and rejects `diesel-async`/`tokio`/`tokio-postgres` in synchronous
    graphs.
  - CI `packaged-consumer` job provisions a digest-pinned health-checked
    `postgres:17-alpine` service, exposes
    `PACKAGED_CONSUMER_POSTGRES_URL` only to the test step, and the gate redacts
    the URL value from retained command logs and failure summaries.
  - `make test-packaged-consumer` with the disposable local PostgreSQL service
    (podman container `packaged-consumer-pg-269` on `127.0.0.1:55499`) passed
    all five cases against archive SHA-256
    `653bb52f2fa632f1c111f7b9dda813aba231d92d2144ea89c902a6ff75aa6109`
    (working tree at `8a094d3`, dirty; diagnostics
    `target/packaged-consumer/diagnostics/run-1bfewktz`):
    `sqlite-baseline`, `sqlite-bundled`, `postgres-baseline`, `sqlite-async`,
    and `postgres-async` all reported
    `tests::recursive_sequence_returns_rows ... ok` with selected versions
    Diesel 2.4.1, `libsqlite3-sys` 0.40.0 (system) or 0.39.1 (bundled),
    `diesel-async` 0.10.1, `pq-sys` 0.7.10, `tokio` 1.55.1 and
    `tokio-postgres` 0.7.19.
  - Workflow contract tests under the repository `make test-workflow-contracts`
    runner reported 340 passed and one known host-only failure in
    `build_footprint_test.py` under the host `build-limits-rustc` wrapper (the
    wrapper rejects `CARGO_INCREMENTAL=1` in the contract fixture); the direct
    local pytest run of all packaged-consumer contract tests passed. Updated
    the documentation-contract negative control so corrupting every MSRV
    statement in README is required when the guarantee is stated more than once.
  - `make check-fmt` passed (including rustfmt of all five consumer fixtures
    and `mdtablefix`). `make test-feature-isolation` passed (16 harness tests,
    including the nested feature-absence fixtures). `cargo +1.88 check --lib
    --locked --all-features` passed.
  - M4 CodeRabbit review reported five minor findings, all repaired: the
    Makefile now exports `PACKAGED_CONSUMER_POSTGRES_URL` as environment data
    instead of interpolating it into a double-quoted recipe assignment, with a
    contract test proving a literal `$` in the password survives; a typo
    (`digest-pinned`) was corrected; the graph-test `tree` factory has a
    `Callable` annotation; and three test docstrings gained NumPy-style
    `Parameters` sections. After the Makefile repair, `make check-fmt`,
    `make markdownlint`, `make spelling`, `make interrogate`, `make yamllint`,
    `make actionlint`, the packaged/documentation contract pytest suite
    (142 passed) and `make test-packaged-consumer` (all five cases PASS,
    diagnostics `target/packaged-consumer/diagnostics/run-sv54yz6j`) were
    re-run successfully.
- [ ] Milestone M5: run full gates, CodeRabbit review, push, open draft PR,
  babysit to equilibrium and squash-merge. Local gates on the M5 checkpoint
  (`94dc88d`): `make test` passed (13 test binaries, including 2 trybuild, 29
  build-standard and 91 unit tests, 25 PostgreSQL tests, 8 SQLite recursive and
  8 SQLite statement-cache tests, plus 3 examples and the 10 documentation
  contracts tests); `make check-fmt`, `make markdownlint` (0 issues),
  `make spelling`, `make test-prepare-pg-worker`, `make yamllint`,
  `make actionlint` and `make interrogate` (100%) passed; the direct pytest run
  of `tests/workflow_contracts` reported 341 passed and only the host-only
  failure of:

  ```text
  build_footprint_test.py::test_the_documented_incremental_override_turns_incremental_back_on
  ```

  under the host `build-limits-rustc` wrapper. The local
  `coderabbit review --agent` on `94dc88d` over `aff48bd` reported two minor
  findings and one unverified documentation finding; all three were repaired:
  `redact()` now removes the URL's password component (raw and percent-decoded,
  including malformed percent escapes) from retained logs and failure
  summaries, the missing-URL CLI test rejects any consumer `PASS` or `FAIL`
  record, and the parametrized graph and checks tests document their Parameters.
  `cs delta aff48bd HEAD --error-on-warnings` and the working-tree
  `cs delta --error-on-warnings` are clean after extracting the CLI test's
  case-result assertions and parameter docs. A second local CodeRabbit review
  on the repaired head reported seven findings, all addressed: the release
  guide names `docs/releases/v<version>.md`; `_credential_components` has a
  one-line summary with the libpq rationale moved to a comment; the two
  PostgreSQL property diagnostics use `concat!()` with explicit format
  arguments; the async PostgreSQL cache tests share an `rstest` fixture; the
  CLI test uses explicit `Scenario` records including `missing_url`; the job
  contract test parses the service URL and binds its host, port, user, password
  and database to the service definition; and the migration guide names the
  `bundled-sqlcipher` / `sqlcipher-src =419.0.6` advisory exception and
  `RUSTSEC-2026-0502`. The PostgreSQL lane re-ran 25 tests including both async
  cache tests. A third local CodeRabbit review on `1695d74` reported one minor
  finding: the `TemporaryDatabase` guard in the PostgreSQL statement-cache
  tests was dropped before the connection because bindings in a tuple pattern
  drop in reverse declaration order (tuple fields themselves drop in
  declaration order). The seeded fixture now returns
  `(TemporaryDatabase, PgConnection, CacheRecorder)` and each test binds
  `let (_temp_db, mut conn, recorder) = …`, so the temporary database is
  removed only after its connection closes. The PostgreSQL lane re-ran 25 tests
  with no cleanup warnings and the fix was committed as `60005cc`.

  Final-head validation and qualification on `b73e4be` (full SHA
  `b73e4bef70f6f36284269e0ec741f64ec3b1141c`): `make check-fmt`,
  `make markdownlint`, `make spelling`, `make nixie`, `make yamllint`,
  `make actionlint`, `make test-prepare-pg-worker` and `make interrogate`
  (100%) passed; `make lint` and `make test` passed on `f4fc6a6`. No Rust
  source, `Cargo.toml` or `Cargo.lock` changed after `f4fc6a6`; the changes
  after that commit are the `Makefile`, the migration guide, and Python
  packaging scripts and contract tests (`scripts/packaged_consumer_checks.py`,
  `scripts/test_packaged_consumer.py`,
  `tests/workflow_contracts/packaged_consumer_checks_test.py` and
  `tests/workflow_contracts/packaged_consumer_job_test.py`), covered by direct
  pytest runs of `tests/workflow_contracts` (364 passed; the host-only
  `build_footprint_test` incremental-override case fails under the host compile
  wrapper and passes on the uncached hosted runner) and
  `scripts/test_packaged_consumer.py`. `cs delta --error-on-warnings` was
  clean. Eight local `coderabbit review --agent` rounds on the branch were
  addressed; the final round on `b73e4be` reported zero findings. A clean
  standalone clone at `b73e4be` qualified the candidate archive
  `diesel-cte-ext-0.4.0.crate` (SHA-256
  `496429301a16804ffe9ebc55c9b9517ed44ddbd778767c60c970f889f5c3d577`, 194
  files): all five consumer cases passed with no Git or unreleased path
  dependency, `make package-crates` matched the recorded digest,
  `release_candidate.py` recorded the candidate, `survey` returned
  `action=publish`, `make publish-check EXPECTED_DIGESTS=...` verified the
  dry-run publish archive, and `check-rehearsal` passed. The draft PR is #273,
  opened at `b73e4be`; because that commit carried a checkpoint workflow-skip
  marker, an empty commit `0928a6dc5067dd36218373122f910326ce5c3267` (same
  tree) was pushed without a marker so pull-request CI ran on the candidate
  tree. Hosted CI on `0928a6dc` passed: CI `build-test`, `msrv`,
  `postgres-tests`, `feature-isolation` and `packaged-consumer`; Release dry
  run; Fresh consumer; and CodeScene (six gates, `cs delta` locally clean).

  Post-assessment repairs on `84c1d5b` (2027-01-02): the ExecPlan assessment
  (`execplan-269-84c1d5b-m5`, verdict incomplete) and original-issue assessment
  (`issue-269-84c1d5b-m5`, verdict incomplete) reported no production-code
  defect and asked for three things, all addressed before the next push:
  - Deterministic A, B, A projection alternation on synchronous SQLite and both
    async paths. `tests/sqlite_statement_cache.rs` now runs A, B, A on the
    synchronous connection and asserts each projection's rows plus two cache
    insertions and three query starts; its async SQLite test runs A, B, A with
    the swapped rows, two insertions and three starts; and
    `tests/postgres_recursive_support/statement_cache_async.rs` runs FORWARD,
    SWAPPED, FORWARD on one async PostgreSQL connection with per-step rows, two
    insertions and three starts. The synchronous PostgreSQL test already ran
    A, B, A, B.
  - Static-query-ID negative control, run in a disposable copy of the candidate
    worktree with `WithCte::QueryId = Self` and `HAS_STATIC_QUERY_ID = true`.
    SQLite cache target: 6 passed, 2 failed. The deterministic test failed at
    `pairs (b, a)` with `expected [(30, 1)], got [(1, 30)]` and the property
    test failed at step 1 `(["b", "a"])` with `expected [(30, 1)], got [(1,
    30)]`, minimal input `[Forward, Swapped]`. PostgreSQL target: 22 passed, 3
    failed. The synchronous projection test failed at step 1 with `expected
    [(30, 1)], got [(1, 30)]`, the async PostgreSQL test failed with `async
    projection rows: expected [(30, 1)], got [(1, 30)]`, and the property test
    failed at step 1 `(["a", "b"])` with `expected [(1, 30)], got [(30, 1)]`,
    minimal input `[Swapped, Forward]`. The async SQLite test still passes under
    that control because `diesel-async` 0.10.1's `SyncConnectionWrapper` wraps
    the query in Diesel's `CollectedQuery`, whose `QueryId` is `()` and
    `HAS_STATIC_QUERY_ID` is `false`, so the wrapper's cache key does not use
    the CTE's `QueryId`; async SQLite projection separation is instead
    demonstrated by the per-step rows and cache counts, while async PostgreSQL
    does discriminate against static identity. Receipts: scratch
    `evidence/pr-273-review/negative-controls/run-static-id-control.sh`,
    `static-id-control-final.log`, `static-id-control-final.summary`,
    `static-id-control-postgres.log` and `static-id-control-postgres.status`.
    The beta1 blanket-opt-out control remains the M1 red result of 0 `CacheQuery`
    events.
  - MXD requalification against the `b73e4be` extracted v0.4.0 final archive
    (SHA-256
    `496429301a16804ffe9ebc55c9b9517ed44ddbd778767c60c970f889f5c3d577`) at
    pinned revision `43b9a15301fbe6c66316c46f7c7faa67b5058732`, in a disposable
    clone with only the workspace dependency replaced by exact `=0.4.0` path
    dependency and offline lockfile update; MXD's live pin stays
    `=0.4.0-beta1`. `make test-sqlite` passed: 656 passed, 3 skipped across 40
    binaries, including the five `cte_statement_cache` tests and the CTE path
    scenarios (bundle/category paths, empty-database root lookup, file node
    paths, article transaction rollback, repeated CTE queries, empty database
    file paths, article lookup negative controls, legacy upgrade preserving CTE
    paths, property and recursive-builder tests). `make test-postgres` passed:
    571 passed, 3 skipped across 40 binaries plus 58 `test-util` library tests,
    including both `cte_statement_cache_postgres` tests, the eight
    `cte_path_tests::postgres_entry` scenarios, recursive builder tests and
    legacy upgrade backfill. `pgtestkit` 0.9.1's per-cluster data directories
    required a private `PG_EMBED_ROOT`; an earlier attempt with one explicit
    `PG_DATA_DIR` failed `initdb` with "directory exists but is not empty"
    because nextest runs one process per test against that single directory, an
    environment mismatch rather than an archive defect. Receipts:
    `/home/leynos/.cache/dcte7-mxd-final/evidence/test-sqlite.log` (status 0),
    `test-postgres-derived.log`, its `.summary` and status 0. That run remains
    scoped to the `b73e4be` archive; it is not treated as covering the
    `467ad26` archive.

  Candidate qualification and requalification at `467ad26` (full SHA
  `467ad26392dd765c6d6023ae164fa81c9f23f766`), 2027-01-02:
  - A clean standalone clone at `467ad26` qualified the candidate archive
    `diesel-cte-ext-0.4.0.crate` (SHA-256
    `abeed23279c0687aa79827953dcdc8fb14eedff53be7b0bd14ad08f71f09b290`, 194
    files, `.cargo_vcs_info.json` sha1 `467ad26392dd765c6d6023ae164fa81c9f23f766`).
    All five fresh resolver-2 consumer cases (`sqlite-baseline`,
    `sqlite-bundled`, `postgres-baseline`, `sqlite-async`, `postgres-async`)
    passed with no Git or unreleased path dependency; resolved versions were
    Diesel 2.4.1, `libsqlite3-sys` 0.40.0 (system) or 0.39.1 (bundled),
    `diesel-async` 0.10.1, `pq-sys` 0.7.10, `tokio` 1.55.1 and
    `tokio-postgres` 0.7.19. `make package-crates` matched the recorded digest,
    `release_candidate.py record --commit 467ad26... --tag v0.4.0` recorded the
    candidate, the archive inventory listed 194 files, `survey` returned
    `action=publish`, `make publish-check EXPECTED_DIGESTS=...` (with
    `LADING_SKIP_PREFLIGHT=true`) verified the dry-run publish archive, and
    `check-rehearsal` passed. Receipts under
    `/home/leynos/.lody/repos/github---leynos---diesel-cte-ext.scratch/evidence/issue-269-candidate-467ad26392dd765c6d6023ae164fa81c9f23f766/`:
    `candidate.json`, `consumers/run-gurwncld` (all five PASS), `digests`,
    `inventory`, `survey`, `rehearsal` and `passed` (equal to `467ad26`). An
    earlier qualification attempt in the same directory failed `postgres-baseline`
    because the wrapper wrote embedded quotes into `PACKAGED_CONSUMER_POSTGRES_URL`;
    the fixed URL env was used for the passing run.
  - MXD requalification against the extracted `467ad26` archive (SHA-256
    `abeed23279c0687aa79827953dcdc8fb14eedff53be7b0bd14ad08f71f09b290`) at
    pinned revision `43b9a15301fbe6c66316c46f7c7faa67b5058732`, in a disposable
    clone with only the workspace dependency replaced by exact `=0.4.0` path
    dependency to the extracted archive and offline lockfile update;
    `cargo metadata --offline --locked` confirmed the path dependency;
    MXD's live pin stays `=0.4.0-beta1`. `make test-sqlite` passed: 656 passed,
    3 skipped, including the five `cte_statement_cache` tests. `make test-postgres`
    passed: 571 passed, 3 skipped plus 58 `test-util` library tests, including
    both `cte_statement_cache_postgres` tests, using a private
    `PG_EMBED_ROOT` with `PG_PASSWORD` and the pinned `pg_worker`. Receipts:
    `/home/leynos/.cache/dcte7-mxd-final/evidence/test-sqlite-abeed232.log`
    (status 0) and `test-postgres-abeed232.log` (status 0).
  - Local gates on `467ad26`: `make check-fmt`, `make lint` (docs, Clippy with
    all targets and features, and Whitaker), `make test` (including 25
    PostgreSQL tests, 8 SQLite statement-cache tests with the A, B, A paths,
    trybuild, documentation contracts and examples), `make test-postgres`
    (25 passed, 0 failed on the committed head), `make markdownlint`,
    `make spelling`, `make nixie` and `make test-feature-isolation` (16 passed)
    all passed. The PostgreSQL lane also ran 25 tests directly with the
    private `PG_EMBED_ROOT`. Hosted CI on `467ad26` passed `build-test`, `msrv`,
    `postgres-tests`, `feature-isolation`, `packaged-consumer`, the Release dry
    run, Fresh consumer and CodeScene; `cs delta aff48bd 467ad26
    --error-on-warnings` was clean.

  Post-follow-up repairs at `5a42a67` (2027-01-02): the candidate-bound
  assessments `execplan-269-5a42a67-m5` and `issue-269-5a42a67-m5` found no
  further production-code defect or test omission; both asked for the Context
  and orientation baseline wording, pre-merge checks, and final/landing
  qualification. Correction and disposition:
  - Corrected `src/cte.rs` in Context and orientation to describe the blanket
    `unsafe_to_cache_prepared()` call as pre-M1 baseline behaviour.
  - CodeRabbit's pre-merge checks on `5a42a67` reported Unit Architecture
    (error: extract the secret-redaction helpers from
    `packaged_consumer_checks.py`) and User-Facing Documentation (warning:
    document prepared-statement caching in `docs/users-guide.md`). The
    redaction helpers and their tests moved to
    `scripts/packaged_consumer_redaction.py` and
    `tests/workflow_contracts/packaged_consumer_redaction_test.py`;
    `docs/users-guide.md` gained a "Prepared-statement caching" section;
    `docs/developers-guide.md` records the split.
  - Local repairs passed `make check-fmt`, `make markdownlint`, `make spelling`,
    `make interrogate` (100%) and the direct `tests/workflow_contracts` pytest
    run (369 passed; the recorded host-only `build_footprint_test`
    incremental-override failure remains). Because the repairs change tracked
    files, the candidate archive digest and MXD qualification receipts for the
    repaired head are to be produced after committing that head; the `467ad26`
    receipts remain scoped to that revision.

  Remaining M5 work: commit and push the pre-merge repairs, run the repaired
  head's candidate archive qualification and MXD requalification at pinned
  revision `43b9a15301fbe6c66316c46f7c7faa67b5058732`, clear the CodeRabbit
  pre-merge rows and obtained candidate-bound assessment confirmation, mark the
  PR ready, and complete the formal review and squash-merge once at
  equilibrium. After merge, repeat the package and release dry-run
  qualification at the landing commit, record the release readiness without
  publishing, and reconcile issue #262; publication remains a separate
  owner-authorized action.

## Surprises & discoveries

- Diesel 2.4.1's `StatementCacheKey::Sql` contains both `sql` and `bind_types`.
  The beta1 comment claiming SQL-text-only keying is incorrect for the
  supported Diesel line.
- Diesel's `CacheQuery` instrumentation event is emitted when a statement is
  *inserted* into the statement cache, and the `cached_statement_non_generic`
  callback is reused on later lookups without emitting a second `CacheQuery`
  event. A cache-reuse test must therefore expect one event on first execution
  and none on the repeat, while checking rows on both executions.
- `SqlLiteral` (`diesel::dsl::sql`) calls `unsafe_to_cache_prepared()` in
  `walk_ast`, so raw-SQL CTE tests remain intentionally uncacheable.
- The packaged-consumer fixtures previously covered three synchronous cases.
  M4 adds `sqlite-async` and `postgres-async` templates and graph checks that
  require `diesel-async` 0.10.x for the selected backend, `tokio`, and (for
  PostgreSQL) `tokio-postgres`, while rejecting the other backend's packages
  and any async stack in synchronous graphs.
- PostgreSQL execution from a fresh packaged consumer is non-trivial because
  the repository's PostgreSQL tests use embedded `pgtestkit`. M4 follows the
  CodeRabbit plan's choice: both PostgreSQL fixtures read
  `PACKAGED_CONSUMER_POSTGRES_URL` and execute a recursive CTE against a
  provisioned health-checked service; the CI job provisions a digest-pinned
  `postgres:17-alpine` service container and a missing or unreachable URL fails
  the gate. The compile-and-render probe was removed from the baseline fixture.
- `pgtestkit` defaults `max_connections` to 20. With the added PostgreSQL
  tests (now 25 parallel test cases plus admin connections used to clone and
  drop template databases), the existing PostgreSQL lane failed with
  `FATAL: sorry, too many clients already`, including in unrelated recursive
  and timezone tests. Using:

  ```text
  shared_cluster_handle_in(injected_env_with([("PG_MAX_CONNECTIONS", Some("100"))]))
  ```

  avoids changing the process environment and fixes the suite; the default 20
  is retained for anyone calling `shared_cluster_handle` directly.

## Decision log

- 2027-01-01: Treat the PostgreSQL bind-type acceptance criterion as requiring
  two typed `WithCte` queries with identical rendered SQL but distinct SQL
  types for the same placeholder. Diesel's `select(sql).bind` marks the
  fragment unsafe to cache, so it cannot satisfy the criterion. The design uses
  a typed Diesel expression that renders the same SQL while binding different
  SQL types, and asserts the `CacheQuery` event count plus correct typed rows.

- 2027-01-01: Keep the statement-cache decision in a dedicated ADR 0008 and a
  developer-guide section rather than rewriting ADR-0004 or ADR-0006; those
  accepted records retain their original decisions and ADR-0004 already points
  to ADR-0006 for the later dependency change. The SQLite troubleshooting
  subsection uses prose and inline code rather than a new fenced block so the
  documentation-contract inventory stays at its existing 21 examples and
  unregistered fences cannot drift.
- 2027-01-01: Bump the manifest version to `0.4.0` before finalizing the
  documentation examples because `documentation_contracts.manifests` accepts
  `=0.4.0` only when the package version has no prerelease suffix. The version
  bump and template requirement updates remain in the same working tree as the
  M3 documentation so the executable contracts match final metadata.
- 2027-01-01: Name the packaged PostgreSQL service variable
  `PACKAGED_CONSUMER_POSTGRES_URL` rather than `POSTGRES_TEST_URL`. It is
  scoped to the qualification gate, matches the existing `PACKAGED_CONSUMER_*`
  Make variables, and does not reuse the downstream MXD abstraction that the
  repository explicitly rejected in the pg-embed plan. The gate forwards only
  that variable and redacts its value from retained `CargoRunner` logs and
  failure summaries.

## Context and orientation

Key files:

- `src/cte.rs`: baseline `WithCte::walk_ast` (before M1) called
  `out.unsafe_to_cache_prepared()` unconditionally with an incorrect
  SQL-text-only comment; M1 removed that call and replaced the comment with the
  Diesel `StatementCacheKey::Sql { sql, bind_types }` contract. `WithCte` and
  `WithRecursive` both have `HAS_STATIC_QUERY_ID = false`.
- `tests/sqlite_statement_cache.rs`: existing typed and raw-SQL SQLite cache
  tests.
- `tests/sqlite_recursive.rs`: recursive, UNION/UNION ALL and async SQLite
  tests.
- `tests/postgres_recursive.rs` and `tests/postgres_recursive_support/*.rs`:
  embedded PostgreSQL tests using `pgtestkit::fixtures::shared_cluster_handle`
  and template-cloned temporary databases.
- `tests/search_sql_properties.rs`: proptest rendering example.
- `scripts/test_packaged_consumer.py`, `scripts/packaged_consumer_*.py`,
  `tests/packaged_consumer/*`: packaged-consumer qualification gate.
- `tests/feature_isolation/*`: locked feature-isolation fixtures and harness.
- `scripts/documentation_contracts/*`,
  `scripts/test_documentation_contracts.py`: executable documentation contracts.
- `docs/v0-4-0-migration-guide.md`, `docs/users-guide.md`,
  `docs/developers-guide.md`, `docs/releases/v0.4.0-beta1.md`,
  `docs/releases/v0.4.0.md`, `README.md`, `CHANGELOG.md`,
  `docs/releasing-crates.md`,
  `docs/adrs/adr-0008-delegate-prepared-statement-cacheability.md`.

## Milestones

### M1: Restore safe dynamic caching

Goal: remove the blanket opt-out while retaining non-static query identity and
documenting the supported Diesel contract.

Steps:

1. Red: add a cache-reuse test that registers a `CacheQuery`-recording
   instrumentation on one synchronous SQLite connection, runs a typed cacheable
   `WithCte` query twice, asserts both executions return the expected rows and
   that exactly one `CacheQuery` event is recorded. Run it against beta1 and
   confirm it fails with zero events.
2. Green: edit `src/cte.rs` to remove `out.unsafe_to_cache_prepared()` from
   `WithCte::walk_ast`, update the comments to state the Diesel
   `StatementCacheKey::Sql { sql, bind_types }` contract and that constituent
   fragments control cacheability, and re-run the test.
3. Add:
   - SQLite alternating typed CTE projections A, B, A with expected swapped
     rows;
   - PostgreSQL alternating typed CTE projections on the embedded cluster;
   - PostgreSQL identical-SQL distinct-bind-type typed CTE pair on one
     connection, verifying rendered SQL equality, distinct bind metadata,
     correct typed results and non-reuse of incompatible prepared statements;
   - async cache-reuse tests for `SyncConnectionWrapper<SqliteConnection>` and
     `AsyncPgConnection`;
   - an uncacheable constituent test confirming zero `CacheQuery` events and
     correct rows for raw `sql::<T>()` fragments.
4. Run `make test-postgres`, the focused SQLite cache test, and `make test`:

   ```sh
   cargo test --locked --no-default-features --features sqlite,async --test sqlite_statement_cache
   ```

Acceptance: tests fail with the beta1 blanket opt-out and with a simulated
static query ID; all pass with the implementation.

### M2: Consolidate regression coverage upstream

Steps:

1. Port the substance of MXD's PostgreSQL typed-projection regression into
   `tests/postgres_recursive_support/statement_cache.rs` and wire it through
   `tests/postgres_recursive.rs`.
2. Add a bounded `proptest` with fixed seed over sequences of typed CTE
   operations on one connection, explicit expected results and a fresh
   connection oracle, varying runtime column order.
3. Keep existing recursive, UNION/UNION ALL, SEARCH, feature-isolation and
   async behaviour intact.

Acceptance: `make test-postgres` lists the new tests; property cases are
reproducible and shrinkable.

### M3: Documentation for v0.4.0 final

Steps:

1. Add SQLite linkage troubleshooting to `docs/v0-4-0-migration-guide.md`,
   qualifying host/configuration dependence and documenting
   `SQLITE3_NO_PKG_CONFIG=1`.
2. Update migration guide, user guide, developer guide, README, release notes
   (`docs/releases/v0.4.0.md`), changelog and maintained dependency examples to
   v0.4.0 final while preserving prerelease history.
3. Update documentation contract registry if version forms change; run
   `make test-documentation-contracts`, `make check-fmt`, `make markdownlint`,
   `make spelling`, `make nixie`.

### M4: Version metadata and packaged-consumer extension

Steps:

1. Set `Cargo.toml` version to `0.4.0`; regenerate root and feature-isolation
   lockfiles; update fixture exact requirements to `=0.4.0`.
2. Extend `scripts/packaged_consumer_*.py` and `tests/packaged_consumer/` with
   `sqlite-async` and `postgres-async` fresh unlocked consumers using
   `default-features = false` and `features = ["sqlite", "async"]` or
   `["postgres", "async"]`; verify one compatible Diesel 2.4 / diesel-async
   0.10 family, no cross-backend leak, synchronous graphs omit async, and each
   selected connection path executes a minimal CTE.
3. Update workflow contract tests and fake Cargo launcher.

Acceptance: `make test-workflow-contracts`, `make test-feature-isolation`,
`make test-packaged-consumer`, and Rust 1.88 library check pass.

### M5: Final qualification and delivery

Steps:

1. Run full gates sequentially and capture evidence under `/tmp`.
2. Run `coderabbit review --agent`; clear concerns.
3. Commit, push, open a draft PR referencing issue #269 and the Lody session.
4. Babysit CI and CodeRabbit; squash-merge when at equilibrium, or report an
   intractable impasse.

## Verification plan

- Invariant V1: `WithCte` and `WithRecursive` both report
  `HAS_STATIC_QUERY_ID == false`. Verified by unit test and compile-time
  constants.
- Invariant V2: a cacheable typed `WithCte` query is inserted into Diesel's
  statement cache once and reused. Verified by `CacheQuery` instrumentation
  count (one on first execution, none on repeat) plus row assertions; negative
  control is the beta1 blanket opt-out (zero events).
- Invariant V3: alternating runtime projections never reuse the wrong cached
  statement. Verified by A, B, A sequences on SQLite and PostgreSQL; negative
  control is a static query ID implementation.
- Invariant V4: identical rendered SQL with distinct bind SQL types on
  PostgreSQL is cached under distinct keys. Verified by comparing rendered SQL
  text, checking distinct `PgTypeMetadata` bind types through execution and
  cache-event counts, and asserting correct typed results.
- Invariant V5: uncacheable constituent fragments still bypass the cache.
  Verified by zero `CacheQuery` events with raw `sql::<T>()`.
- Invariant V6: async paths behave identically through
  `SyncConnectionWrapper<SqliteConnection>` and `AsyncPgConnection`.
- Axioms: Diesel 2.4.1 and `diesel-async` 0.10.1 are external contracts; the
  tests observe their public instrumentation and execution behaviour rather
  than internal cache implementation.

## Outcomes & Retrospective

Pending.

## Revision note

- 2027-01-01: M4 implementation added async packaged fixtures, live
  PostgreSQL execution through `PACKAGED_CONSUMER_POSTGRES_URL`, graph and CI
  contract tests, URL redaction, and documentation updates. The PostgreSQL
  tolerance was resolved in favour of the supplied coding plan's provisioned
  service. The M4 live gate passed all five consumers; the documentation
  contract negative-control fix was added after the M4 implementation and
  `make test-feature-isolation` plus the Rust 1.88 check remained to finish
  before the M4 commit.
- 2027-01-02: M5 local validation and review preparations: full `make test`
  and documentation/tooling gates passed on `94dc88d`; the clean-clone packaged
  consumer and release-candidate qualification are to run from a standalone
  clone at the final candidate commit; the M5 CodeRabbit repairs (password
  component redaction, missing-URL CLI assertion and parameter docstrings) were
  validated locally and committed on top of `94dc88d`.
- 2027-01-02: Recorded the third M5 CodeRabbit repair (drop the temporary
  PostgreSQL database only after its connection in the statement-cache tests)
  and the remaining qualification sequence: final-head gates and local
  CodeRabbit pass, clean-clone candidate qualification with the disposable
  PostgreSQL service, draft PR and delivery, then landing-commit
  requalification and MXD requalification at the pinned revision. The branch
  head must be fixed before the clean-clone qualification so its archive digest
  matches the published candidate.
- 2027-01-02: M5 final-head validation, clean-clone candidate qualification,
  and draft PR #273 at `0928a6dc5067dd36218373122f910326ce5c3267` (tree of
  `b73e4be`) are recorded in Progress. Remaining: assessments, formal review,
  ready transition, merge, landing-commit qualification, and MXD
  requalification at `43b9a15301fbe6c66316c46f7c7faa67b5058732`.
- 2027-01-02: Post-assessment repairs recorded in Progress: A, B, A
  alternation on synchronous SQLite and both async paths; the static-query-ID
  negative control with its receipts and the `CollectedQuery` explanation for
  the async SQLite pass; the corrected description of changes after `f4fc6a6`
  (Makefile, migration guide, Python scripts and contract tests, not
  Python-only); and the completed MXD SQLite and PostgreSQL requalification
  against the extracted final archive at pinned revision `43b9a153`. The head
  moves to a new commit carrying the test changes, so the candidate archive
  digest must be requalified at that head and at the landing commit before
  publication.
- 2027-01-02: Reconciled the post-assessment qualification evidence at
  `467ad26`. The `49642930…` MXD run is retained for the `b73e4be` archive and
  the new `467ad26` archive (`abeed232…`) has its own clean-clone candidate
  qualification receipts (`action=publish`, digest match, rehearsal pass) and
  MXD requalification receipts (SQLite 656 passed/3 skipped; PostgreSQL 571
  passed/3 skipped plus 58 `test-util`). Local gates and hosted CI on `467ad26`
  are recorded. Remaining: follow-up assessment replies, formal review, ready
  transition, merge, landing-commit qualification and issue #262 reconciliation.
- 2027-01-02: Corrected the `src/cte.rs` entry in Context and orientation to
  describe the blanket `unsafe_to_cache_prepared()` call as baseline (pre-M1)
  behaviour, since M1 removed it and replaced the comment. The plan now names
  the candidate archive and MXD qualification by revision explicitly: the
  `abeed232…` archive identifies the tree at `467ad26`; a docs-only commit
  changes the packaged archive because the ExecPlan is included in the crate and
  `.cargo_vcs_info.json` embeds the commit SHA. The final candidate archive,
  MXD requalification and release dry run are therefore identified at the
  landing revision after merge.

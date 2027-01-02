# Developer guide

## Contributor toolchain

The pinned Rust toolchain is **1.99.1** and includes `rustfmt`, `clippy`, and
`rust-analyzer`. The pin moved from 1.94.0 to 1.99.1 on 2026-10-31 with
Dependabot's toolchain bump, carried here with the snapshot refresh the newer
compiler needed. The dev-only `pgtestkit` 0.9.1 dependency, together with its
`postgresql_embedded`, `postgresql_archive`, `postgresql_commands` and `sqlx`
dependencies, declares a Rust 1.94 floor. The repository pin stays above that
floor. The library declares Rust 1.88 as its minimum supported Rust version
(MSRV). Run `rustup toolchain install` from the repository root after changing
`rust-toolchain.toml` so local language-server, formatting, and linting
behaviour stays aligned with Continuous Integration (CI). Run `make typecheck`
to type-check every target with all features enabled.

The lockfile needs no `smallvec` pin. `pgtestkit` 0.9.1 dropped the YAML parser
that pulled in a `smallvec` 2.0 pre-release, which under `resolver = "2"` could
need Rust 1.100; see
[pg-embed-setup-unpriv#523](https://github.com/leynos/pg-embed-setup-unpriv/issues/523).

## Minimum supported Rust version

`Cargo.toml` declares `rust-version = "1.88"`, the lowest toolchain on which
the library builds with the locked dependencies. Diesel 2.4 and `diesel-async`
0.10 both require Rust 1.88, and Cargo applies one `rust-version` to the whole
package, so synchronous-only consumers also need Rust 1.88 or newer. The `msrv`
job in the CI workflow reads that value from `Cargo.toml`, installs the
toolchain and runs `cargo check --lib --locked --all-features` with empty
`RUSTFLAGS`; it builds the library only, so the dev-dependencies that raise the
contributor toolchain do not apply to it. Raise `rust-version` and its release
note together when a dependency bump needs a newer compiler. The pin in
`rust-toolchain.toml` is a separate fact, kept current by Dependabot's
`rust-toolchain` entry. The Diesel 2.4 and `diesel-async` 0.10 upgrade and its
MSRV consequence are recorded in
[ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md).

## Spelling policy

Run the spelling gate with:

```bash
make spelling
```

`TYPOS_CONFIG_BUILDER_VERSION` in the `Makefile` pins the
`typos-config-builder` release the gate runs (currently `v0.1.3`). Raise it
together with the regenerated `typos.toml`, never on its own.

The gate enforces en-GB-oxendict spelling in tracked Markdown prose.
`make markdownlint` depends on it, so linting Markdown also checks spelling.

The tracked `typos.toml` is regenerated on every run from the live shared
dictionary and the repository-specific `typos.local.toml` overlay. Because the
dictionary is live, `typos.toml` must never be drift checked in Continuous
Integration (CI); a regenerated file differing from the committed copy is
expected.

Do not edit generated entries in `typos.toml`. Put only narrow
repository-specific proper nouns, quoted upstream titles, fixtures, stems or
exclusions in `typos.local.toml`.

The shared dictionary is maintained in `leynos/agent-helper-scripts`. Its
repository-local cache and freshness metadata are untracked. The gate replaces
the cache only when the authoritative copy is newer and reuses a valid cached
copy while offline. The gate also enforces exact phrase corrections that Typos
cannot match, because it splits hyphenated phrases into separate words.

Keep upstream API spellings in inline or fenced code where practical. The
spelling gate deliberately ignores code spans and fenced code blocks.

## Recursive search ordering

Recursive CTE search ordering is exposed through `SearchStyle` and
`WithRecursive::with_search`. `SearchStyle` is public because callers choose
between breadth-first and depth-first traversal. `SearchConfig` stays
crate-private because it is only the builder's stored rendering state; callers
should not construct or inspect it directly.

`with_search` accepts either one static column name or a static list of column
names. The static requirement matches the rest of the builder API, which stores
identifier names by reference and lets Diesel quote them during SQL rendering.
The renderer rejects empty and duplicate search-column lists before emitting
SQL. The CTE and search renderers share `push_identifier_list` only for comma
separation and Diesel quoting. Each caller validates its own list and supplies
any surrounding syntax.

PostgreSQL supports the SQL-standard `SEARCH ... BY ... SET ...` clause, so the
query fragment renders it only for `diesel::pg::Pg`. SQLite does not support
`SEARCH` or `CYCLE`, and other backends should not receive silently unsupported
syntax. The backend gate therefore returns a query-builder error when
`search_config` is present for any non-PostgreSQL backend.

## Prepared-statement caching

`WithCte` and `WithRecursive` report `QueryId = ()` with
`HAS_STATIC_QUERY_ID = false`. Their rendered SQL depends on runtime data that
the Rust type does not capture: the CTE name, the runtime column list, and, for
recursive CTEs, whether the recursive term uses `UNION` or `UNION ALL`. Diesel
must therefore never reuse a cached prepared statement merely because two
queries share a Rust type.

Diesel 2.4 and `diesel-async` 0.10 key dynamic queries by
`StatementCacheKey::Sql { sql, bind_types }`. The rendered SQL string and the
bound parameter SQL types are both part of the key, so two `WithCte` queries
that render the same SQL with different bind types, such as an integer and a
text parameter in the same position, receive separate cached statements. The
SQLite backend supplies an empty bind-type list and keys on SQL alone. The
extension does not add its own cache, cache key, or global state.

`WithCte::walk_ast` leaves cacheability to its constituent fragments instead of
calling `unsafe_to_cache_prepared()` itself. Typed fragments such as `Bound` and
`SelectStatement` remain cacheable, while a fragment that marks itself unsafe,
such as `SqlLiteral` from `diesel::dsl::sql`, still opts the whole statement
out. The regression tests in `tests/sqlite_statement_cache.rs` and
`tests/postgres_recursive_support/statement_cache*.rs` register Diesel's public
`Instrumentation` on one real connection and count `CacheQuery` insertions and
`StartQuery` executions. They cover SQLite and PostgreSQL, the
`SyncConnectionWrapper<SqliteConnection>` and `AsyncPgConnection` wrappers,
alternating runtime column lists, identical rendered SQL with distinct
PostgreSQL bind types, uncacheable raw-SQL fragments, and fixed-seed bounded
`proptest` sequences with a fresh-connection oracle. The decision is recorded in
[ADR 0008](adrs/adr-0008-delegate-prepared-statement-cacheability.md).

## Python docstring coverage

`make lint` first runs `make interrogate`. The target needs `uv` and `python3`
3.9 or newer and runs interrogate 1.7.0 through the vendored
`scripts/uv_gate.py` helper (offline first, with no `UV` override) at
`--fail-under 100` with `-vv` over `scripts` and `tests` (add a new Python
directory to `INTERROGATE_TARGETS` in the `Makefile`). A `uv` that reports only
`Git operation failed` for a source missing from the cache is not retried
online: warm the cache once with `uv tool run`. It fails on any undocumented
definition and on any `MISSED` row, because interrogate rounds its percentage
to one decimal. `tests/workflow_contracts/interrogate_gate_test.py` asserts the
wiring and runs the target against a stub tool.

## Mutation testing

The scheduled `cargo-mutants` workflow builds with `--all-features`. A mutant
inside a variant excluded by that feature set cannot be observed by the run,
even when another supported feature configuration exercises the behaviour.

The shared-workflow reference remains pinned to a commit SHA for supply-chain
integrity. Dependabot manages that SHA; do not duplicate it in tests or
documentation, because Dependabot updates only the workflow reference.

Use `#[cfg_attr(test, mutants::skip)]` only for such configuration-bound
mutants. Keep the attribute on the narrowest affected item and add a comment
that identifies the excluded configuration, the existing behavioural coverage,
and the tracking issue. The `mutants` dev-dependency exists solely so these
test-only attributes resolve. Do not skip mutants that can be exercised by the
workflow's feature set; strengthen the relevant tests instead.

### Workflow contract tests

`.github/workflows/mutation-testing.yml` is a thin caller of the shared
reusable workflow `leynos/shared-actions/.github/workflows/mutation-cargo.yml`.
The heavy lifting — running `cargo-mutants` and summarizing survivors — lives in
`shared-actions`; this repository carries only declarative configuration. The
run is informational only: it never gates a pull request, and survivors are
reported through the job summary and downloadable artefacts for triage into
tests rather than enforced as a blocking check.

The caller currently sets three inputs:

- `exclude-globs: "src/test_support.rs"` — keeps survivors from the unit-test
  scaffolding module out of the report, since they are noise rather than
  genuine test gaps.
- `extra-args: "--all-features"` — mirrors the repository's canonical test
  baseline (`make test` runs with all features enabled), so feature-gated code
  is compiled and exercised against mutants.
- `setup-commands` — rejects missing or multiple `pgtestkit` versions in
  `Cargo.lock` and installs `pgtestkit` and `pg_worker` from the release
  archive matching that single version. Every `pgtestkit` cluster lifecycle
  launches `pg_worker`, including the unprivileged path mutation runs take, so
  without the worker the PostgreSQL tests would fail. This snippet deliberately
  uses its own version check and PATH install instead of
  `make prepare-pg-worker`: the shared reusable workflow runs it on an
  ephemeral runner and invokes `cargo test` directly without exporting
  `PG_EMBEDDED_WORKER`, so `pg_worker` must be on `PATH`. It therefore omits
  the Make target's exclusive lock, versioned cache, digest stamp and
  fixture-lockfile alignment, which protect concurrent local preparations and
  the separate feature-isolation workspace; it keeps the single-root-version
  check and verifies `pgtestkit --version` after installation.

Every other input keeps the shared workflow's default, including `paths`, which
this repository does not set.

`tests/workflow_contracts/mutation_testing_test.py` parses the caller with
PyYAML and pins the shape it must uphold, failing the pull request when the
caller drifts rather than letting the breakage surface only in a scheduled run.
Run it locally with `make test-workflow-contracts` (this wraps
`$(UV_GATE) tool --python 3.13 --from 'pytest==9.2.0' --with 'pyyaml==6.0.3'
--with 'hypothesis==6.151.9' -- pytest tests/workflow_contracts -q`,
through the vendored helper). The test validates:

- job permissions are exactly least-privilege (`contents: read`,
  `id-token: write`), and the workflow-level default token scope is empty;
- `concurrency` serializes runs per ref (`cancel-in-progress: false`);
- the daily 09:35 UTC schedule remains, and `workflow_dispatch` is present
  without the legacy `branch` input; and
- `uses:` names the shared `mutation-cargo.yml` workflow and ends with a
  40-character hexadecimal commit SHA; and
- the `with:` block carries exactly the three inputs above and no others.

The test validates only the SHA's shape, not its value. Dependabot continues to
manage the exact pin, so its updates do not require a matching test change; the
contract merely prevents the reusable workflow from being repointed at a
branch, tag, or abbreviated revision.

## Coverage publication

Pull-request continuous integration (CI) generates LCOV coverage and ratchets
it against the baseline written by `coverage-main.yml`. The pull-request lane
publishes no coverage artefact, never contacts CodeScene, and never receives
`CS_ACCESS_TOKEN`, so a change in CodeScene's application programming interface
(API) cannot hold a pull request.

`coverage-main.yml` is the only publisher. On each push to `main` it refreshes
the ratchet baseline and uploads the report to CodeScene. It also runs on
demand through `workflow_dispatch`, for merges that fire no push event: a
dispatch on `main` uploads a fresh report, but the shared action advances the
baseline only on a push, so the ratchet catches up at the next push to `main`.
No `env` binds `CS_ACCESS_TOKEN`: a check step writes whether the secret is
set, from an expression evaluated before its shell runs, and the upload step
receives the token only as its `access-token` input, because the uploader is a
composite action that would pass its step's `env` to its nested steps. The
upload runs only when the token is present and the ref is `refs/heads/main`, so
a dispatch from a branch cannot publish that branch's coverage as the trunk's.

The publisher's concurrency group is keyed on the ref alone and never cancels a
run in progress, so runs on `main` never overlap, and a newer trigger replaces
an older pending run rather than queueing behind it. GitHub does not promise to
start runs in trigger order, so this does not guarantee commit order: an older
run that starts late can publish its commit's coverage after a newer one, and
the next push supersedes it. A manual re-run of an older run keeps its SHA and
its run id: it republishes that commit's coverage to CodeScene, but replaces no
ratchet baseline while the original run's cache entry survives, because the
shared action saves each baseline under a key that includes the run id. If that
entry is gone, never saved or since evicted, a re-run of a push saves the older
commit's baseline again, the shared action restores the newest entry under the
key prefix, and later ratchets read the older baseline until the next push
saves a newer one. That stale-order risk is accepted. A re-run of a dispatch
saves no baseline, since the shared action saves one only on a push.

Two gaps are known and accepted, and both are tracked in
[shared-actions issue 518](https://github.com/leynos/shared-actions/issues/518):

- Merges made by the Dependabot automerge workflow use `GITHUB_TOKEN` and fire
  no push event, so they are measured only at the next push to `main` or a
  manual dispatch.
- A dispatch that replaces a pending push writes no baseline, since the shared
  action saves one only on a push, so the ratchet baseline stays behind until
  the next push. A dispatch made before a push can also reach the concurrency
  group after it, replace it and upload the older commit; that is part of the
  stale-order risk accepted above.

No other workflow a push starts, directly or through a local call, may generate
coverage outside the pull-request guard, and none, the publisher included, may
run a local action, whose `action.yml` the contract does not read, so the
publisher is the only baseline writer. Both coverage steps select the same
inputs at the same `shared-actions` pin because the pull-request ratchet is
only meaningful against a baseline measured the same way.

`make test-workflow-contracts` holds this shape by running
`cv005-contracts check`, the shared contract library in `leynos/shared-actions`
(`packages/cv005-contracts`), from a full commit named by `CV005_CONTRACTS_REF`
in the Makefile, and CI runs it as its own step. A fix to the rules is
therefore a pin bump. The target needs `uv`, which fetches the Python 3.13 the
library runs under. The repository's parameters are in `.github/cv005.toml`: its
`repository` name and the `[selection]` inputs the baseline measures, which
the publisher's generator must carry and every pull-request lane must match.
The library's own suite proves each rule refuses the shape it exists to refuse,
so this repository keeps no copy of the readers or the refusal cases. Its rules
read every workflow a pull request can start, from its own events, reviews and
comments, a merge queue, or a push not confined to `main` or tags, following
local reusable-workflow calls, `workflow_run` chains and local composite
actions, and refuse any mention of the CodeScene host, uploader, client, or
token there. They also refuse `continue-on-error` wherever it would turn a
failed ratchet or upload green, and they read workflows strictly, so a
duplicate key is refused rather than silently resolved.

## Compile-fail UI tests

Compile-time contracts for macros and type-level behaviour are covered by the
`trybuild` harness in `tests/trybuild.rs`. Add CTE-focused fixtures under
`tests/ui/` with the `cte_` prefix. Keep each fixture self-documenting with a
`//!` module comment that states the guarantee being protected and `///`
comments on the fixture functions, including `main`, that name the invalid
invocation being exercised.

Use `compile_fail` fixtures for invalid macro invocations, invalid type-level
column combinations, and builder inputs that should fail Diesel trait bounds at
compile time. Keep runtime SQL rendering assertions focused on valid behaviour
in the existing unit and integration tests.

Feature-selection contracts belong in the `feature_isolation` workspace
instead, because they need a build where a feature is off. Its
`feature-absence` crates hold trybuild `feature_` fixtures for each unselected
axis; see the [feature isolation gate](#feature-isolation-gate).

Refresh asserted diagnostics only after deliberately changing the expected
compiler output:

```bash
TRYBUILD=overwrite cargo test --test trybuild --all-features
cargo test --test trybuild --all-features
```

The 17-column `table_columns!` fixture needs Diesel's `32-column-tables`
feature enabled for dev builds. Without that feature, Diesel's own `table!`
macro rejects the table definition before this crate reaches its `ColumnNames`
boundary. Keep that feature in `[dev-dependencies]` only, so production feature
selection remains unchanged.

## Feature isolation gate

The `postgres` and `sqlite` features must stay independently selectable, and
`diesel-async` must appear only when `async` is selected. The root package
cannot prove this: its `[dev-dependencies]` enable both backends and the async
stack, so `cargo tree --edges normal` on the root package still unifies the
dev-dependency features. The gate therefore builds downstream consumers.

`tests/feature_isolation/` is a virtual workspace with its own `Cargo.lock` and
nine members: the eight fixtures `defaults`, `feature-absence`,
`feature-absence-postgres`, `feature-absence-sync`, `postgres-sync`,
`postgres-async`, `sqlite-sync`, and `sqlite-async`, plus the `harness` package
that drives them. The three `feature-absence` fixtures prove with trybuild that
an unselected feature grants no `RecursiveCTEExt` implementation:
`feature-absence` selects only `sqlite`, `feature-absence-postgres` selects only
`postgres`, and `feature-absence-sync` selects both backends without `async`
while declaring `diesel-async` directly so the asynchronous connection types
resolve. Each compiles the types behind the unselected feature itself, so a
compile-fail case can only fail because the extension implementation is absent.
The harness has no normal dependencies; `proptest` is a dev-dependency used
only by its manifest-parser property tests. Each rotation fixture declares
`diesel` (and, for async cases, `diesel-async`) without backend features, so
the connection type must come from `diesel-cte-ext`'s feature wiring. The
`defaults` fixture leaves `default-features` unset, so it checks the published
default backend set with and without `async`. The PostgreSQL fixtures use
`pgtestkit` 0.9.1 as a dev-dependency and run against the embedded cluster; the
SQLite fixtures use an in-memory database. The workspace is excluded from
`cargo package`, and its lockfile pins the fixtures' resolved versions: the
embedded PostgreSQL stack and Diesel match the root lock, while some other
transitive patch versions differ. Refresh it when a fixture manifest changes or
the root package version changes.

Run a feature-absence trybuild case on its own after fetching the fixture
workspace dependencies, for example:

```bash
cargo fetch --locked --manifest-path tests/feature_isolation/Cargo.toml
cargo test --manifest-path tests/feature_isolation/Cargo.toml \
  -p feature-absence --test feature_absence --locked --offline
```

The fetch is required on a fresh checkout because the test command runs offline;
`make prepare-feature-isolation` performs the same fetch. The
`make test-feature-isolation` matrix runs all three cases.

Run the gate with:

```bash
make test-feature-isolation
```

The target first runs `prepare-feature-isolation`, which prepares the locked
`pg_worker` through `make prepare-pg-worker` (including the root/fixture
lockfile version check described below), fetches the fixture workspace, and
builds every fixture test target with `cargo test --workspace --no-run`,
mirroring `prepare-nested-builds`. It then runs the harness once with
`--include-ignored`, so the parser and assertion unit tests and the ignored
matrix test in `tests/feature_isolation/harness/src/matrix.rs` share one build
and one environment, reusing those artefacts. The harness runs with
`PG_EMBEDDED_WORKER` and `PG_EMBED_ROOT=target/pg-embed`, the same derived root
and worker that `make test` exports, so the PostgreSQL fixtures can start their
shared cluster without a separate runtime-provisioning step. For each
single-backend fixture the harness runs `cargo check --lib` (compile-time
isolation), `cargo tree --edges normal` (the normal dependency graph), and
`cargo test --lib` (a recursive CTE through the selected connection type). It
also checks the default and default-plus-async graphs, the combined
default-backend graph by enabling the fixtures' `both` feature, and compiles
the root library with no features and with `async` alone. Cargo commands run
offline against `target/feature-isolation` after the fetch, and the standard
`RUSTFLAGS` composition applies.

`pgtestkit` 0.9.1 extracts the PostgreSQL archive through `postgresql_archive`
0.22, which honours hard-link members, so the `UTC` and `Etc/UTC` timezone
aliases are present in a fresh binary cache and Diesel's `SET TIME ZONE 'UTC'`
succeeds without a local alias-repair step. A binary cache entry filled by an
older extractor can still lack the aliases; `pgtestkit` 0.9.1 treats it as a
miss and repairs it. An installation directory in the same state fails the
bootstrap with an error naming it: follow section 3 of the
[v0.9.1 upgrade note](pgtestkit-v0-9-1-migration-guide.md) before deleting it.
The former setup-only runtime helper and timezone-alias repair workaround were
retired when the fixtures moved to `pgtestkit`; they are no longer part of the
gate.

The `feature-isolation` job in `.github/workflows/ci.yml` runs the same target
on `ubuntu-24.04`, installs `tzdata`, `libxml2`, and `libgssapi-krb5-2`, and
sets `TZDIR=/usr/share/zoneinfo` and `GITHUB_TOKEN` for the authenticated
release lookup.

The graph assertions are: no `libsqlite3-sys` in PostgreSQL-only graphs, no
`pq-sys` or `tokio-postgres` in SQLite-only graphs, and no `diesel-async` in
synchronous graphs.

To verify the gate itself, temporarily restore the old `diesel-async` feature
list and strong backend references in the root manifest, then run two separate
controls. The matrix stops at the first failure, so one ordinary run cannot
report both leaks:

1. `make test-feature-isolation` must fail on the PostgreSQL case with
   `fixture postgres-sync must not select libsqlite3-sys in its normal graph`.
2. Run the harness's targeted negative controls, which exercise the same
   `assert_async_state` assertion the matrix uses:

   ```bash
   CARGO_TARGET_DIR=target/feature-isolation/harness \
     cargo test --manifest-path tests/feature_isolation/Cargo.toml \
     -p feature-isolation-harness --lib --locked --offline \
     assertions::tests
   ```

   `synchronous_graph_is_rejected_when_it_contains_diesel_async` feeds the old
   manifest's synchronous graph, with `diesel-async` carrying
   `async-connection-wrapper`, `postgres`, `sqlite`, `sync-connection-wrapper`,
   `tokio`, and `tokio-postgres`, into the assertion and requires it to fail
   with
   `sqlite-sync is synchronous but the normal graph contains diesel-async`.
   That is the leak the first failure masks. The other three cases prove the
   assertion still accepts a clean synchronous graph, rejects an async fixture
   without `diesel-async`, and rejects an async fixture with the wrong backend,
   so it cannot pass vacuously.

Restore the manifest afterwards. The feature contract and rejected alternatives
are recorded in
[ADR 0004](adrs/adr-0004-independent-diesel-backend-features.md).

## Packaged consumer gate

The feature-isolation gate uses a checked-in lockfile. To prove that a fresh
synchronous consumer can resolve the candidate archive against Diesel 2.4, the
`make test-packaged-consumer` target builds the candidate archive and
materializes each template under `tests/packaged_consumer/` in a new temporary
directory outside the repository. The script rewrites the fixture's path
dependency to the extracted archive, then runs Cargo from the consumer
directory, so the checkout's `.cargo/config.toml` and lockfile cannot affect
resolution.

The five fixture crates sit outside the workspace, so `cargo fmt --all` skips
them. Both `make fmt` and `make check-fmt` run `rustfmt --edition 2024` on
`tests/packaged_consumer/*/src/lib.rs`. The check adds `--check`.

Override `RUSTFMT` (default `rustfmt`) to select the fixture formatter. For
`make test-packaged-consumer`, `PYTHON` defaults to `python3`,
`PACKAGED_CONSUMER_SCRIPT` to `$(CURDIR)/scripts/test_packaged_consumer.py`, and
`PACKAGED_CONSUMER_DIAGNOSTICS` to
`$(CURDIR)/target/packaged-consumer/diagnostics`. Pass overrides on the Make
command line. Both PostgreSQL fixture cases also require
`PACKAGED_CONSUMER_POSTGRES_URL` to name a reachable disposable PostgreSQL test
database; the qualification fails before packaging when that variable is
missing or empty.

The gate uses the shared Cargo cache. Configuration checks use the child
environment's `CARGO_HOME` or the `.cargo` directory under its absolute `HOME`.
Without either, qualification stops before resolution. The runner rejects a
locked template before extraction and copies only the rendered manifest into
the diagnostics directory. Before resolution, `packaged_consumer_sources.py`
rejects patches, path or source overrides, configuration includes and
command-line configuration overrides. After resolution it records the lockfile
sources in `sources.txt` and accepts only crates.io dependencies apart from the
two local packages. The archive module checks the packaged manifest, and the
runner extracts it for each case. `packaged_consumer_redaction.py` owns URL and
credential-component redaction for retained logs and failure summaries;
`packaged_consumer_checks.py` holds the shared case definitions, error type and
diagnostic truncation helper. Hypothesis 6.151.9 exercises diagnostic byte
limits, numeric version ordering and tree parsing in the workflow contract
suite.

The command-line entry point owns environment selection and reporting. Only the
bounded collector accepts an injected pipe reader, so tests can simulate read
errors while exercising real process cleanup. Source classification returns
sanitized report rows and unexpected package names. The writer preserves that
evidence even when qualification fails.

The gate keeps command execution local to `CargoRunner`, which binds Cargo to a
working directory and environment. `ConsumerContext` shares archive and output
paths across the five cases. Each case extracts its own copy and uses a
separate build directory.

The five fixtures are `sqlite-baseline`, `sqlite-bundled`, `postgres-baseline`,
`sqlite-async`, and `postgres-async`. Each declares an explicit resolver-2
workspace, no existing lockfile, no patches or dependency overrides, and no
root dev-dependencies. The package dependency uses an exact `=0.4.0` version.
The synchronous fixtures select only their backend feature; the asynchronous
fixtures select only their backend plus `async`, with `diesel` and
`diesel-async` default features disabled. The bundled SQLite fixture also
requires `libsqlite3-sys = "~0.39.0"` with the `bundled` feature. For each
fixture the script runs `cargo generate-lockfile` online, then asserts the
normal graph from `cargo tree --locked --edges normal --format '{p}|{f}'`:
Diesel must be 2.4.x with only the expected backend; SQLite must select
`libsqlite3-sys` 0.39 or newer (and exactly 0.39.x with `bundled` for the
bundled case); PostgreSQL must select `pq-sys`; asynchronous cases must select
one `diesel-async` 0.10.x with the chosen backend and Tokio; and synchronous
cases must omit the async stack. No single-backend graph may contain the other
backend's packages. It then runs `cargo test --locked` and requires the
fixture's recursive CTE test to pass. The baseline, bundled and asynchronous
SQLite tests load `[1, 2, 3, 4, 5]` from an in-memory database or its async
wrapper; both PostgreSQL fixtures connect to `PACKAGED_CONSUMER_POSTGRES_URL`
and load the same sequence synchronously or through `AsyncPgConnection`. A
missing URL, connection failure or unexecuted named test fails the gate.

On Linux the gate drains both child process streams concurrently, retaining at
most 256 KiB per stream. An overflow or timeout fails the Cargo command and
triggers cleanup of its process group. The gate never validates a truncated
dependency tree. Each Cargo command has four hours to finish, including pipe
draining. Each Git or Cargo version probe runs from the checkout with a
30-second limit. A failed probe stops qualification so the report never
presents missing provenance as a successful run. Cleanup has a separate
five-second allowance.

The command-line entry point publishes the packaged manifest and digest before
probing the checkout. Each case then materializes a workspace, verifies the
resolved sources and normal tree, and runs its named test. The resolution step
saves sanitized source rows before rejecting any unexpected packages.

After the named test passes, the same consumer launcher runs
`cargo rustc --locked --lib -- --version`. This lets Cargo select the compiler
using the consumer configuration, environment and launcher toolchain. Each case
records the compiler in `rustc.log` and the run summary. The compiler command
uses the same deadline as the consumer build.

`CandidatePackage` carries the inspected archive and its evidence from
packaging to publication. `CaseResult` carries each outcome to the summary
formatter. These records belong to the qualification scripts only.

Each invocation gives Cargo a private package output directory under
`target/packaged-consumer/archive-*`. The digest and all extractions use the
same archive, even when another invocation packages concurrently. The
PostgreSQL cases execute through the live service and assert the returned rows;
neither relies on Diesel's debug formatting.

Each run creates a fresh directory under `target/packaged-consumer/diagnostics`
and prints its path. Earlier runs remain intact. The directory contains the
candidate archive SHA-256, the normalized archive manifest, each consumer's
rendered manifest, generated `Cargo.lock`, normal tree, and per-command logs.
The `packaged-consumer` CI job provisions a disposable, health-checked
PostgreSQL service container, passes its database URL to
`PACKAGED_CONSUMER_POSTGRES_URL`, runs the same Make target, and uploads the
diagnostics directory with `actions/upload-artifact` using `if: always()`, so a
failure retains the exact resolver or compiler diagnostic. The service is local
to qualification, its URL is passed only to the test step, and the gate redacts
the URL value and its password component from retained command logs and failure
summaries.

The fixture directories are listed in the root package's `exclude`, and the
script inspects the `.crate` archive for both `tests/feature_isolation/` and
`tests/packaged_consumer/` before continuing. The script rewrites each
template's `diesel-cte-ext` path and exact version from the root manifest, so
the placeholder version only needs to keep the expected literal shape. The
feature-isolation workspace's `Cargo.lock` records the package version and must
be regenerated when the package version changes. The compatibility evidence and
the Cargo weak-feature background are recorded in
[ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md).

## Release and qualification commands

Run the local gates in the order used by the repository, because each step
reuses the shared build cache:

```bash
make check-fmt
make lint
make test
make test-feature-isolation
make test-packaged-consumer
make test-prepare-pg-worker
make test-workflow-contracts
RUSTFLAGS="" cargo +1.88 check --lib --locked --all-features
cargo package --locked --no-verify
```

`make test-packaged-consumer` generates fresh lockfiles online and therefore
needs network access to the crates.io index; it deliberately does not inherit
the checkout lockfile. The other targets reuse the locked workspace. The
`make release` target builds `target/release/libdiesel_cte_ext.rlib`; it leaves
the platform linker in place, and its recipe does not add the development
standard's `RUSTFLAGS`. The `msrv` CI job uses the pinned Rust 1.88 toolchain
with empty `RUSTFLAGS`, matching a release consumer's minimum build.

The packaged-consumer job runs on the repository's pinned `1.99.1` toolchain.
On Linux its native prerequisites are `pkg-config`, `libsqlite3-dev`, and
`libpq-dev` for the Diesel backends, `mold` for the development standard's
linker, and `git`, `bash`, and `python3` for the qualification script. The
feature-isolation job runs `make prepare-pg-worker` to install the matching
worker. `pgtestkit` provisions the embedded cluster during the tests. The
packaged-consumer fixture builds run outside the repository, so the Makefile
passes the composed `RUSTFLAGS` (including `-Clink-arg=-fuse-ld=mold` on Linux)
explicitly to the script; without that composition they would use the platform
linker.

## PostgreSQL test support

This crate uses `pgtestkit` for PostgreSQL-backed integration tests because
embedded PostgreSQL setup crosses process, filesystem, and privilege
boundaries. Keeping that behaviour in a dedicated helper avoids scattering
directory ownership, PostgreSQL binary caching, password file handling, and
cluster lifecycle policy through this crate's tests.

The dependency is especially important for sandboxed agentic development. These
workspaces often run automation as `root`, while PostgreSQL refuses to
initialize or run as `root`. `pgtestkit` detects that case, prepares the
runtime and data directories with the permissions PostgreSQL expects, and
delegates lifecycle commands to a worker helper that drops to the `nobody`
user. The test harness can therefore keep its original process identity without
mutating the effective user ID mid-test.

Local PostgreSQL tests should prefer the existing `pgtestkit` helpers instead
of starting PostgreSQL directly. This keeps root and unprivileged execution
paths aligned, preserves deterministic environment variables such as
`PGPASSFILE` and `TZDIR`, and makes failures easier to diagnose in Continuous
Integration (CI) and agent sandboxes.

PostgreSQL integration tests use one shared embedded cluster per test process
and create one template-cloned temporary database for each test. The shared
cluster avoids repeated PostgreSQL bootstrap work, while each
`TemporaryDatabase` keeps mutable database state isolated between tests. Tests
use the `tests/postgres_recursive.rs` `shared_cluster()` helper, which applies
the documented `PG_MAX_CONNECTIONS` override through the injected environment
so the shared cluster admits the parallel suite's temporary databases and
administrative connections without mutating the process environment, and use the
`pgtestkit::{BootstrapResult, ClusterHandle, TemporaryDatabase}` root
re-exports. The default `pgtestkit` limit remains 20 for other callers.

The fixture architecture is recorded in
[ADR 0001](adrs/adr-0001-adopt-shared-pg-embed-test-cluster.md) and the
`pgtestkit` adoption in
[ADR 0005](adrs/adr-0005-adopt-pgtestkit-for-embedded-postgresql-tests.md).

Use `make test` for the supported local test workflow. `prepare-pg-worker`
requires `cargo-binstall` for a cold archive install and `flock` for the
release lock, alongside Cargo and `jq`, on `PATH`. It reads the locked
`pgtestkit` version from `cargo metadata --locked`, installs the matching
release archive into a versioned `target/pgtestkit-<version>` cache directory
with `cargo binstall`, verifies it through the sibling `pgtestkit --version`
binary (`pg_worker` itself exposes no version flag), and copies the archive's
`pg_worker` to `PG_WORKER_PATH` when the destination is absent or differs.
`make test` exports `PG_EMBEDDED_WORKER` and `PG_EMBED_ROOT=target/pg-embed`,
then runs `cargo test --all-targets --all-features`. Under that derived root
`pgtestkit` creates the shared install tree and per-cluster data slots,
sweeping dead slots and isolating concurrent test processes.
`make test-postgres` runs only `tests/postgres_recursive.rs` through the same
setup; the CI `postgres-tests` job uses it so the PostgreSQL tests execute on
pull requests outside `cfg(coverage)`. That job pins `ubuntu-24.04` and
installs the runtime packages that the pgtestkit users' guide documents for it.
Ubuntu 26.04 has no package for `libxml2.so.2`, so it supports only archives
that bundle it, such as 18.6.1 and the current default 19.0.0. Its test step
receives the repository token as `GITHUB_TOKEN` because `postgresql_archive`
lists theseus-rs releases through `api.github.com`, where unauthenticated
shared runner IPs hit rate limits (HTTP 403).

Before that run, `make test` pays for the trybuild tests' nested builds outside
the timed run: it builds the test binaries with `cargo test --no-run`, then
runs the `trybuild` test binary once, because a plain `--no-run` leaves
trybuild's own build tree (`target/tests/trybuild`) empty. Both commands use
`WARM_FLAGS`, which is `CARGO_FLAGS` without `--all-targets`. `CARGO_FLAGS`
holds the build shape (features, profile, target); `TEST_FLAGS` only selects
tests (a name, `--`) and never reaches the warm-up, so a selection cannot fail
it or select nothing.

The two coverage jobs warm the same nested target directory before measurement.
They run `make fetch-locked` and then
`cargo test --workspace --locked --offline --test trybuild` with
`RUSTFLAGS=-D warnings`. This matches the coverage jobs' default features, host
target and debug profile without the Makefile's all-feature selection or Linux
linker override. The outer coverage binary is instrumented separately. The
nested builds use trybuild's own compiler flags and `target/tests/trybuild` in
both steps.

The `prepare-pg-worker` recipe is an orchestration wrapper around two
repository-internal scripts with explicit inputs and outputs. The query unit,
`scripts/resolve_pgtestkit_version.sh`, requires a single `pgtestkit` version
from `cargo metadata --locked`, rejects missing or multiple root versions,
checks that every `pgtestkit` entry in the separate
`tests/feature_isolation/Cargo.lock` resolves that same version, and prints
that version. The installation unit, `scripts/prepare_pg_worker.sh`, takes the
version, workspace root and output path; it takes an exclusive `flock` on
`target/.pgtestkit-<version>.lock` so concurrent preparations serialize, then
reuses `target/pgtestkit-<version>/{pgtestkit,pg_worker}` only when the sibling
`pgtestkit --version` reports that exact version and the worker digest matches
the install stamp written after a verified archive install. Otherwise it
removes that versioned directory and installs the release archive with:

```bash
cargo binstall --no-confirm --install-path "target/pgtestkit-<version>" \
  --strategies crate-meta-data "pgtestkit@=<version>"
```

After verification it writes the stamp atomically, fails when the version is
wrong or `pg_worker` is absent from the archive, and installs the archive
worker atomically to `PG_WORKER_PATH` unless the destination is executable and
already has identical contents. The installation script removes a temporary
file on `EXIT` and exits non-zero on `HUP`, `INT` or `TERM`, so a signal during
`cargo binstall` stops before verification or publication. The Makefile's
`fetch-locked` prerequisite and both scripts accept the `CARGO` override: an
existing executable path is kept as one argument even when it contains spaces,
while other values such as `CARGO='cargo +stable'` are split into a command and
its arguments so the toolchain selector reaches `cargo fetch`, `cargo metadata`
and `cargo binstall`. The default destination is `target/pg_worker`; overriding
`PG_WORKER_PATH` with a different filename copies the verified worker to that
exact path. These scripts are internal to this build; callers use
`make prepare-pg-worker` rather than invoking them directly. Run
`make test-prepare-pg-worker` to exercise success, reuse, stale or
non-executable destination replacement, tampered or missing archive worker
reinstall, version mismatch, custom worker filename, coordinated concurrent
preparations held at the release lock, a signal during installation, metadata
failure and failed-download paths with fake tooling.

For the focused PostgreSQL integration test, run:

```bash
make test-postgres
```

Direct invocations that bypass `make` must prepare the worker and export
`PG_EMBEDDED_WORKER` themselves:

```bash
make prepare-pg-worker
PG_EMBEDDED_WORKER="${PWD}/target/pg_worker" \
  PG_EMBED_ROOT="${PWD}/target/pg-embed" \
  cargo test --all-features --test postgres_recursive
```

This crate does not currently support external PostgreSQL test URLs. The test
suite relies on embedded PostgreSQL so local, CI and sandboxed agent runs use
the same lifecycle and cleanup behaviour.

For usage details, see
[`docs/pgtestkit-users-guide.md`](pgtestkit-users-guide.md), the
[`v0.9.0 migration guide`](pgtestkit-v0-9-0-migration-guide.md) and the
[`v0.9.1 upgrade note`](pgtestkit-v0-9-1-migration-guide.md). The repository's
adoption assessment, harness inventory and benchmark evidence are recorded in
[`docs/pgtestkit-adoption-assessment.md`](pgtestkit-adoption-assessment.md) and
[`docs/postmortems/pgtestkit-v0-9-0-adoption.md`](postmortems/pgtestkit-v0-9-0-adoption.md).

## Fetching dependencies before tests

Some tests start their own `cargo`. Cargo resolves dependencies while it holds
the package-cache lock in `$CARGO_HOME`, so a nested `cargo` that resolves cold
can wait on another build for many minutes, or reach the network in the middle
of a test. `make test` therefore runs `cargo fetch --locked` first, for the
effective test target (`CARGO_BUILD_TARGET` when set, otherwise the host), and
a failed fetch stops the run before any test starts. Nested cargo calls in
tests then run offline. Prepare a direct `cargo test` or `cargo nextest` run
with the same fetch first. The estate lint rule `nested-cargo-offline-tests`
checks both halves. No Cargo configuration file here sets `build.target`; if
one ever does, the fetch must name that target too.

## The build standard

Development, test, lint, and typecheck builds use the `mold` linker on Linux;
the parallel frontend flag is nightly-only, and the pinned `1.99.1` is stable,
so it is not used. These are defaults in `.cargo/config.toml`, which Cargo
discovers on its own, so a bare `cargo build` gets them. `mold` ships for Linux
only, so the linker flag lives in a Linux-only table and macOS and Windows keep
their platform linker. Cargo selects one `rustflags` source rather than merging
them, so every source repeats the same flags apart from the linker.

An assigned `RUSTFLAGS` replaces the configuration's flags, so the Makefile
recipes that set it compose the standard's flags onto any inherited value (CI's
`setup-rust` exports one). Two builds are deliberately excluded: coverage
assigns `RUSTFLAGS` without the fast flags, because a measurement should not
depend on them, and the release recipe and workflow keep the platform linker,
because they assign `RUSTFLAGS` (even an empty value displaces the
configuration). Cargo has no per-profile `rustflags`, so a direct
`cargo build --release` takes the configuration's flags unless `RUSTFLAGS` is
assigned too.

On Linux, install `mold` before building: the configuration names it, so a
build without it fails at link time. CI installs it through `setup-rust`'s
`install-mold` input. `tests/build_standard_contract.rs` holds the standard. It
reads the configuration sources, the commands `make -n` prints for each
development target on a Linux host and a macOS host (each keeping the caller's
own `RUSTFLAGS`) and for each coverage and release target on a Linux host, and
the `setup-rust` steps of the CI workflows (each must pass `install-mold`), so
a flag lost through a recipe or workflow edit fails there. The decision is
recorded in [ADR 0003](adrs/adr-0003-rust-build-standard.md).

### Development build footprint

The development profile sets `incremental = false` and `debug = 0` in the root
`Cargo.toml`, so a dev build keeps no incremental state or debug information.
To debug, set `CARGO_PROFILE_DEV_DEBUG=true`; to rebuild incrementally, set
`CARGO_INCREMENTAL=1` (unset any `sccache` wrapper first, which refuses
incremental builds). The pin is stable, so the native Cargo metadata key
(`[unstable] embed-metadata`) does not apply and the configuration must not
carry it. `tests/workflow_contracts/build_footprint_test.py` holds the settings
and proves them, with both overrides, at the Cargo boundary.

### Cognitive complexity

Cognitive complexity is not gated by Clippy. Clippy's `cognitive_complexity`
scores code after macro expansion, so it counts branching a macro generated,
and neither `Cargo.toml` nor `clippy.toml` enables it. Whitaker's experimental
`macro_aware_cognitive_complexity` gates it at `max_complexity = 9`,
CodeScene's ceiling. `dylint.toml` opts in with
`[whitaker] experimental = ["macro_aware_cognitive_complexity"]`. Fix a finding
by extracting named helpers, never by raising the threshold.

### Whitaker isolation

`make lint` runs Whitaker with the literal `RUSTFLAGS="-D warnings"`. Whitaker
runs under the toolchain its installer manages, so it takes none of the
development standard (no `mold` linker flag and no inherited `RUSTFLAGS`).
`tests/workflow_contracts/whitaker_isolation_test.py` holds that boundary.

### Cranelift

Exception: Cranelift is not the development-profile backend, because Cranelift
requires a nightly toolchain and this repository pins the stable `1.99.1`
(recorded 2026-09-29 on `1.94.0`; the reason, a stable pin, has not changed,
and no measurement was taken on `1.99.1`). Revisit if the repository moves to a
nightly pin.

## Consumer check

`[package.metadata.df12.consumer]` in `Cargo.toml` declares how the crate is
checked as a new dependant would use it: built from its packaged archive, at
`rust-version`, with freshly resolved dependencies. The programs under
`consumer/` are what the check builds and runs, one for each backend. They must
use the public API and need no network, credential or fixture.

The check is the `fresh-consumer` action in `leynos/shared-actions`; its README
describes every key. CI runs it in `.github/workflows/fresh-consumer.yml`, on
every pull request that changes more than documentation, and weekly, because a
dependency's release can break a consumer with no change here. A failed weekly
run raises an issue. The check is not required for merging.

## YAML lint

`make lint` runs `make yamllint` and `make actionlint` as prerequisites.
`make yamllint` runs `yamllint --strict` over every tracked `.yml` and `.yaml`
file, reading `.yamllint.yml`, which extends the estate base
`.yamllint-estate.yml` (a verbatim copy of the concordat canon; do not edit
it). The base ignores Helm chart templates (`**/charts/**/templates/`), so a
tracked file there is passed to yamllint but not checked, and a local `ignore`
in `.yamllint.yml` replaces that entry rather than adding to it. Run it from
the repository root, because yamllint resolves `extends` against the current
directory. `make actionlint` checks the GitHub Actions workflows, accepting the
runner labels in `.github/actionlint.yaml`, and runs ShellCheck over their Bash
and `sh` `run:` scripts when it is on `PATH` (it skips PowerShell steps).

Install the tools locally at the versions CI uses:
`uv tool install yamllint==1.38.0`, and the `actionlint` 1.7.12 and
`shellcheck` 0.11.0 release binaries (a package manager's builds can differ and
change what the lint reports). CI installs the same pinned versions with the
`install-yaml-lint` action of `leynos/shared-actions` before it runs
`make lint`. The `YAMLLINT` and `ACTIONLINT` variables name the commands when
they are not on `PATH`.

## Executable documentation

Run `make test-documentation-contracts` to check the README, users' guide and
migration guide. The normal `make test` gate includes it. The PostgreSQL CI job
runs it outside coverage on the same host as the embedded database tests. Set
`BUILD_JOBS=-j1` to limit Cargo concurrency during documentation builds,
consumer checks, generated tests and example runs.

Place a unique marker such as `<!-- tested-example: guide-names -->` before
each top-level backtick fence. Register the identifier in
`scripts/documentation_contracts/registry.py`. Use a lower-case letter first,
then lower-case letters or digits, with single hyphens between words.
Unsupported fences, unknown identifiers and entries left behind after an
example is removed fail the gate.

The loader in `scripts/documentation_contracts/loader.py` reads the maintained
Markdown as UTF-8 on each run. Historical TOML preserves the old feature
selections for comparison. Current declarations must select the documented
backend and async settings. Bash examples map to fixed invocations. The gate
never evaluates Markdown as shell input. In
`scripts/test_documentation_contracts.py`, pass a target resolver to
`validate(root, resolve_make_target)`. Only the command-line adapter supplies
the real Make dry run. Within `scripts/documentation_contracts`, keep package
and dependency checks in `manifests.py` and workspace creation in
`generation.py`. Generation resolves the repository root before writing paths
into nested manifests.

The preparation target generates a consumer under
`target/documentation-contracts`, fetches dependencies and warms the test
binary before the offline run. Extend the driver in
`scripts/documentation_contracts/rust.py` when adding a Rust example. Execute
queries against in-memory SQLite or temporary PostgreSQL databases. For
fragment constructors without a terminating recursive step, check SQL
generation because executing them would recurse indefinitely. Add a negative
control in `tests/workflow_contracts` that changes the maintained input and
demonstrates the failure.

## Release tooling

Follow the [release procedure](releasing-crates.md) and
[ADR 0007](adrs/adr-0007-bind-trusted-publication-to-a-qualified-archive.md).
The reusable rehearsal in `release-package.yml` runs `make publish-check`. The
protected publication job in `release.yml` runs `make publish-crates`. Both
invoke Lading, which reads the repository's `lading.toml` configuration.
`publish.order` lists the single crate, `diesel-cte-ext`.
`publish.strip_patches = "per-crate"` removes workspace patches for each crate
during staging. `publish.stage_exclude` omits build output in `target` and the
tool environment in `tools/lading/.venv` from the staged copy.
`preflight.unit_tests_only = true` limits Lading's own test phase to unit tests
when preflight runs. The separate repository gates still apply.

The release targets use the pinned stable toolchain and its default backend.
They preserve inherited `RUSTFLAGS`, assigning an empty value when absent to
use the platform linker without adding development flags. Lading runs from a
locked Python 3.14 environment. The explicit `uv sync --locked` step can fetch
its pinned Git dependency on a clean runner before authentication. Only the
publication job invokes the installed tool with `--live`. Under
`scripts/release`, `release_candidate.py` parses arguments and dispatches to
`release_commands.py`. Supply `--manifest-path Cargo.toml` when recording the
candidate. Keep archive and identity validation in `release_artifact.py` and
registry queries and recovery decisions in `release_registry.py`. Shared
identity values and checks belong in `release_validation.py`. Use
`release_rehearsal.py` to validate Lading reports and `release_output.py` to
write the action and version to GitHub Actions output. The Make targets own
Cargo and Lading invocation, and the tag workflow owns credential exchange and
job ordering.

The `package` job in `.github/workflows/release-package.yml` and the local
rehearsal run `make package-crates`. It packages the single crate with
`cargo package --locked -p diesel-cte-ext`.

Spelling and release tooling invoke `uv` directly. The spelling baseline
requires a release tag, while `scripts/uv_gate.py` accepts only a full commit
for Git dependencies. Release tooling uses the locked Lading project with
`uv sync --python 3.14 --project tools/lading --locked`.

The `postgres-tests` job runs `make test-documentation-contracts`, which calls
`make prepare-documentation-contracts` to fetch and warm the generated builds.
The reusable `package` job installs the locked tool through the
`install-lading` prerequisite of `publish-check` for unpublished versions. The
protected `publish-crates-io` job calls `make install-lading` before
authentication and `make publish-crates` with the qualified digests afterwards.

The verification job passes the exact registry version to
`scripts/release/consumer-smoke.sh`. It creates a disposable SQLite consumer
under `target`, fetches dependencies, warms and runs the tests offline and
removes the directory on exit.

The announcement job passes the tag and candidate directory to
`scripts/release/github-release.sh`. It preserves public releases and creates a
draft if needed, setting `--prerelease` for hyphenated tags. It generates
`SHA256SUMS`, uploads the archive, checksums and identity with `--clobber` to
the draft, then makes the draft public.

## Running uv through the helper

Every `uv` call in the Makefile goes through `scripts/uv_gate.py`, a copy of
the helper in
[shared-actions](https://github.com/leynos/shared-actions/tree/main/uv_gate),
with one exception, which does not use the helper: the spelling baseline
requires typos-config-builder at a release tag to be called directly. The
helper cleans the environment, uses the global uv cache, runs offline first,
and goes online at most once, only when uv proves a cache entry, a managed
Python or a Git source is missing. The copy is vendored byte for byte and is
never edited in place: the concordat `uv-gate-baseline` rule audits its digest,
so the repository's file-length and scripting-stack conventions do not apply to
it. `make prepare` installs the locked environment, and every gate that runs
the project depends on it. A caller's `UV=/path/to/uv` is honoured by putting
that uv's directory on `PATH`, so the executable must be named `uv`. A
Git-sourced tool that is not cached yet needs uv 0.11.28 or newer; with an
older uv, running the tool once with `uvx` warms the cache.

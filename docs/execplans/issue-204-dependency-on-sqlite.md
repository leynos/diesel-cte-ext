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
[dependencies]
diesel-cte-ext = { version = "0.3", default-features = false, features = [
    "postgres",
] }
```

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

- Files: escalate if more than 20 non-ExecPlan files change.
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
  Diesel. Severity: low. Likelihood: medium. Mitigation: document that the
  fixture lockfile mirrors the root versions and refresh it with the root
  dependency bump when the feature contract changes.
- Risk: `async` alone (no backend) could be an unsupported combination.
  Severity: low. Likelihood: low. Mitigation: do not claim support for it in
  documentation; the verified matrix is each backend with and without async.

## Progress

- [x] (2026-12-08 00:00Z) Reconnaissance, feature-leak reproduction, and initial
  draft.
- [ ] `EP-M1` Feature wiring changed and validated with a scratch downstream
  probe and the default/all-features gates.
- [ ] `EP-M2` Permanent fixture matrix, harness, Makefile target, and CI job
  added; matrix passes and a negative control fails for the intended reasons.
- [ ] `EP-M3` User and developer guides, changelog, and ExecPlan updated; full
  gates, CodeRabbit review, draft pull request, and merge completed.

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
  `tests/feature_isolation/` containing four binary/lib fixture crates, rather
  than with root-level `cargo tree` calls. Rationale: root dev-dependencies
  unify both backends and mask leaks; the fixtures resolve features as a
  downstream consumer does. Date/Author: 2026-12-08, implementation agent.
- D3. Decision: run the expensive matrix through an ignored root integration
  test invoked by `make test-feature-isolation` and a dedicated CI job, not
  through the default `make test` run. Rationale: `make test` already runs all
  targets and features; the matrix spawns nested Cargo builds and embedded
  PostgreSQL clusters and should be an explicit gate. `#[ignore]` keeps the
  test binary buildable without running the nested work accidentally.
  Date/Author: 2026-12-08, implementation agent.

## Outcomes & retrospective

Pending implementation.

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
  `cargo test --all-targets --all-features` with the mold linker on Linux and
  embedded PostgreSQL environment variables.

Budget survey: this is the first ExecPlan for a feature-gating change in this
repository. The two completed ExecPlans under `docs/execplans/` cover a
`pg-embed-setup-unpriv` adoption and upgrade, which are much larger dependency
changes, so they do not provide comparable budgets. The estimates above cover a
manifest change, four small fixture crates, one integration harness, Makefile
and CI wiring, and guide updates. No budget increases have occurred yet.

Signposts: `docs/users-guide.md` documents the feature flags;
`docs/developers-guide.md` documents build and test policy;
`docs/documentation-style-guide.md` governs prose. The `execplans` and
`firecrawl-mcp` skills were used while drafting. The Cargo Book's feature and
`cargo tree` chapters were consulted for weak dependency syntax and feature
inspection.

## Conformance basis

Upstream artefacts:

- Issue #204, "dependency on sqlite", and its implementation proposal. URL:
  <https://github.com/leynos/diesel-cte-ext/issues/204>. There is no separate
  Terms of Reference or technical design document for this crate, and no
  existing Architectural Decision Record covers feature selection.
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

Observed gaps:

- `GAP-hard-coded-features`: the `diesel-async` dependency declaration enables
  both backends and the complete async stack.
- `GAP-strong-features`: `sqlite` and `postgres` name `diesel-async/<backend>`
  strongly, activating the optional dependency without `async`.
- `GAP-no-downstream-gate`: no test builds a downstream consumer with one
  backend.

Trace links:

```plaintext
Issue #204 -> REQ-independent-backends -> EP-M1 -> scratch downstream probe
Issue #204 -> REQ-defaults, REQ-msrv -> EP-M1 -> default/all-features gates, MSRV check
Issue #204 -> REQ-downstream-proof -> EP-M2 -> tests/feature_isolation matrix
Issue #204 -> REQ-graph-proof -> EP-M2 -> cargo tree assertions in the harness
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

The verification matrix is exactly four consumers: `postgres` alone,
`postgres + async`, `sqlite` alone, and `sqlite + async`.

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
  resolved graph. Domain: the four matrix cases above. Artefact:
  `tests/feature_isolation.rs` and `tests/feature_isolation/Cargo.toml`.
  Evidence: `make test-feature-isolation` exits zero and prints one line per
  case; the negative control (temporarily restoring the old manifest) fails with
  `libsqlite3-sys` in the PostgreSQL case and `diesel-async` in the
  synchronous case. Non-vacuity: the old manifest is the seeded fault; the
  harness names the forbidden package in its failure message, so a wrong
  assertion cannot pass by finding nothing.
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
`resolver = "2"` and four members:

- `postgres-sync`: `diesel` normal dependency without backend features,
  `diesel-cte-ext` with `features = ["postgres"]`, and `pg-embed-setup-unpriv`
  as a dev-dependency with `diesel-support`.
- `postgres-async`: the same plus `tokio` and `diesel-async` normal
  dependencies, and `diesel-cte-ext` with `features = ["async", "postgres"]`.
- `sqlite-sync`: `diesel` and `diesel-cte-ext` with `features = ["sqlite"]`.
- `sqlite-async`: `diesel`, `tokio`, `diesel-async`, and `diesel-cte-ext` with
  `features = ["async", "sqlite"]`.

Each fixture crate root begins with a `//!` comment explaining what it proves.
Each has a small library function that builds and loads a recursive CTE, plus a
`#[test]` that executes it. PostgreSQL tests use `shared_cluster_handle()` and
a temporary database, mirroring `tests/postgres_recursive.rs`; SQLite tests use
`SqliteConnection::establish(":memory:")` or
`SyncConnectionWrapper::<SqliteConnection>::establish(":memory:")`.

Add `tests/feature_isolation.rs`, an integration test marked

```rust
#[ignore = "run via make test-feature-isolation"]
```

that, for each fixture package, runs:

```plaintext
cargo check -p <package> --lib --locked --offline
cargo tree -p <package> --edges normal --locked --offline \
  --prefix none --format '{p}|{f}'
cargo test -p <package> --locked --offline
```

and asserts the invariants above. It uses `CARGO` from the environment, sets
`CARGO_TARGET_DIR` to `target/feature-isolation`, forwards the embedded
PostgreSQL environment, and reports the failing package, forbidden crate, and
observed tree line.

Add a `test-feature-isolation` Makefile target that depends on
`prepare-pg-worker`, fetches the fixture workspace with `cargo fetch --locked`,
creates the writable embedded PostgreSQL base like `test` does, exports the same
`PG_EMBEDDED_WORKER`, `PG_RUNTIME_DIR`, and `PG_DATA_DIR`, and runs the
ignored harness with the standard `RUSTFLAGS` composition.

Add a `feature-isolation` job to `.github/workflows/ci.yml` that installs Rust
with mold, installs `tzdata`, and runs `make test-feature-isolation`.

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

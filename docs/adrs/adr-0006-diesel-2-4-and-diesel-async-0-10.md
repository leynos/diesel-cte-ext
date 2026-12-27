# Architectural decision record (ADR) 0006: Upgrade Diesel to 2.4 and diesel-async to 0.10

## Status

Accepted on 2026-12-21. The optional `diesel-async` dependency moves to `0.10`,
the `diesel` dependency line moves to `2.4`, the declared MSRV moves to Rust
1.88, and the CTE query types implement Diesel 2.4's `RunQueryDslSupport`
marker trait. The independent backend feature contract from
[ADR 0004](adr-0004-independent-diesel-backend-features.md) is preserved.

## Date

2026-12-21.

## Context and problem statement

ADR 0004 made the `postgres` and `sqlite` backend features independent with
weak dependency references:

```toml
sqlite = ["diesel/sqlite", "diesel-async?/sqlite"]
postgres = ["diesel/postgres", "diesel-async?/postgres"]
async = [
    "dep:diesel-async",
    "diesel-async/tokio",
    "diesel-async/async-connection-wrapper",
]
```

The normal dependency graph stopped building `diesel-async` for synchronous
consumers, and the locked feature-isolation fixtures proved that graph with
Diesel 2.3.14. A fresh synchronous consumer requiring Diesel 2.4 still failed
to resolve, however.

Cargo keeps the version requirement of an optional dependency in the resolve
graph when an enabled feature mentions it through a weak reference, even when
the dependency is absent from the built graph ([rust-lang/cargo#10801]). The
optional `diesel-async 0.9` declaration requires `diesel = "~2.3.9"`, which
conflicts with a fresh consumer requiring `diesel = "~2.4.0"` and blocks
`libsqlite3-sys >= 0.39`.

Removing the weak references fixes the synchronous resolution but breaks
asynchronous backend selection: without them, `async` plus `sqlite` or
`postgres` no longer enables the matching `diesel-async` backend, so the
connection types and backend features are missing. Upstream Cargo has not yet
fixed the weak-reference resolution behaviour.

[rust-lang/cargo#10801]: https://github.com/rust-lang/cargo/issues/10801

## Decision drivers

- A fresh resolver-2 synchronous consumer requiring Diesel 2.4 must resolve,
  build, and run without `diesel-async` in its normal dependency graph.
- `async` combined with either backend must keep enabling exactly that backend
  on `diesel-async`.
- The default feature set, public Rust API, and feature names must stay
  unchanged.
- The support for current asynchronous connections must stay on the same
  backend split introduced by ADR 0004.
- The package must publish no new runtime dependency.

## Requirements

### Functional requirements

- SQLite and PostgreSQL synchronous consumers must resolve with Diesel
  `~2.4.0`, including a bundled `libsqlite3-sys` at `~0.39.0`.
- Selecting `postgres` must not compile SQLite, and selecting `sqlite` must
  not compile PostgreSQL or the async stack.
- `async` plus a backend must enable the matching `diesel-async` backend only.
- Recursive CTE queries must remain executable through both synchronous Diesel
  and asynchronous `diesel-async` traits.

### Technical requirements

- The optional `diesel-async` dependency's Diesel requirement must be
  compatible with the Diesel line synchronous consumers resolve.
- The async dependency graph must use a `diesel-async` release compatible with
  Diesel 2.4.
- The declared `rust-version` must match the toolchain required by the locked
  dependency graph.
- A regression gate must package the candidate archive and resolve fresh
  consumers against it, not only against checked-in lockfiles.

## Options considered

### Option A: Keep diesel-async 0.9 and remove the weak backend references

Removing `diesel-async?/sqlite` and `diesel-async?/postgres` makes fresh
synchronous Diesel 2.4 resolution succeed. It also stops `async` combined with
a backend from selecting that backend on `diesel-async`, and the async SQLite
and PostgreSQL fixtures fail to compile. Rejected because it regresses the
async contract.

### Option B: Wait for the Cargo resolver fix

Keeping diesel-async 0.9 preserves the existing lockfiles, but no Cargo release
resolves the weak optional dependency without its Diesel 2.3 constraint, so the
Diesel 2.4 consumer remains blocked. Rejected because this issue's
qualification cannot pass.

### Option C: Upgrade the async dependency graph and repair async query support

Move to `diesel-async 0.10`, which requires `diesel = "~2.4.0"`, and move the
`diesel` dependency line to `2.4`. Diesel 2.4 introduced the
`RunQueryDslSupport` marker trait and now blanket-implements `RunQueryDsl`; the
async `diesel-async 0.10` trait uses the same marker. Implementing the marker
for `WithCte` and `WithRecursive` keeps both execution paths working. Both
Diesel 2.4 and diesel-async 0.10 require Rust 1.88, so the declared package
`rust-version` rises to 1.88.

On 21 December 2026 the owner authorized option 3 for all v0.4.0 builds,
including synchronous consumers. With the original broad Diesel requirement, a
resolver-2 SQLite consumer pinned to Diesel 2.3.14 resolved without the weak
SQLite reference. Restoring it brought in the Diesel 2.4 constraint from
`diesel-async` 0.10 even with async disabled. The locked isolation fixtures
therefore move to Diesel 2.4 alongside the package.

The synchronous consumer's Diesel 2.4 requirement and the optional dependency's
Diesel 2.4 requirement align, so Cargo resolves the weak references without a
conflict while the normal synchronous graph still excludes `diesel-async`.

## Decision outcome

- Declare `diesel = { version = "2.4", default-features = false }`.
- Declare optional
  `diesel-async = { version = "0.10", default-features = false }`.
- Declare `rust-version = "1.88"` and check the library on Rust 1.88 in the
  `msrv` CI job with empty `RUSTFLAGS`.
- Implement `diesel::query_dsl::RunQueryDslSupport` for `WithCte` and
  `WithRecursive` in `src/cte.rs`, replacing the explicit synchronous
  `RunQueryDsl` implementation. The public trait and builder APIs do not change.
- Keep the weak backend feature wiring and the `async` feature from ADR 0004;
  the default feature set remains `["sqlite", "postgres"]`.
- Update the feature-isolation fixture manifests and lockfiles to
  `diesel-async 0.10` and Diesel 2.4. The wrappers still prove that synchronous
  normal graphs omit `diesel-async`.
- Keep `tests/packaged_consumer/` templates excluded from `cargo package`. The
  new `make test-packaged-consumer` gate packages the exact candidate archive
  and uses fresh resolver-2 consumers to generate online lockfiles, assert the
  normal graph and selected versions, and run the synchronous CTE on SQLite
  (system and bundled) while comparing PostgreSQL.
- Record the Rust 1.88 and Diesel 2.4 requirements in the migration guide,
  user guide, developer guide, and changelog.

## Consequences

- Fresh synchronous consumers requiring Diesel 2.4 can resolve and build with
  the `postgres` or `sqlite` feature. `diesel-async` remains absent from their
  normal trees even though Cargo may list it in the lockfile.
- Synchronous consumers on Diesel 2.3 must upgrade to Diesel 2.4, and projects
  using this release need Rust 1.88 or newer. The previous Rust 1.86 MSRV
  guarantee is superseded because Diesel 2.4 and diesel-async 0.10 both require
  Rust 1.88, and Cargo applies one `rust-version` to the whole package.
- Async consumers use `diesel-async 0.10` with the same backend feature
  semantics and CTE API. The `async` feature still enables Tokio and the async
  connection wrapper, and a backend feature still activates only its matching
  `diesel-async` backend.
- The weak optional dependency remains in Cargo's resolution graph for
  synchronous consumers. Future upgrades must keep the optional dependency's
  Diesel requirement compatible with the synchronous Diesel line; the packaged
  consumer gate exercises the worst case with a fresh lockfile.
- The packaged-consumer fixtures, Make target, CI job, and diagnostics upload
  add maintenance surface, but they are excluded from the published archive and
  make a regression in the interaction between weak features and Cargo's
  resolver visible.
- The feature-isolation gate remains the locked-graph regression for backend
  and async feature selection; its fixture lockfiles now record Diesel 2.4.1
  and diesel-async 0.10.1.

## Known risks and limitations

- Cargo may change weak-feature resolution behaviour in a future release; the
  packaged-consumer gate checks the current resolver behaviour rather than
  relying on a particular Cargo issue staying open or closed.
- The packaged PostgreSQL consumer compares resolution, normal-tree isolation,
  and query compilation; PostgreSQL execution remains covered by the embedded
  PostgreSQL feature-isolation and integration suites.
- The CI packaged-consumer job requires network access to generate fresh
  lockfiles and native `libsqlite3-dev`, `libpq-dev`, and `pkg-config` packages.

## Architectural rationale

ADR 0004 chose weak optional features to keep synchronous builds free of the
async stack while letting `async` select one backend. Cargo's current resolver
couples that choice to the optional dependency's Diesel requirement. Aligning
the optional dependency with the Diesel 2.4 line solves the resolver conflict
without changing the feature contract or the public API. Implementing Diesel's
own `RunQueryDslSupport` marker is the smallest trait repair and matches the
upstream model that both synchronous Diesel and `diesel-async` now use.

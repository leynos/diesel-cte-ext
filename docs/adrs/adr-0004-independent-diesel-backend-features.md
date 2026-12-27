# Architectural decision record (ADR) 0004: Make Diesel backends and async support independently selectable

## Status

Accepted on 2026-12-08. The `postgres` and `sqlite` features select their
backend without enabling the optional `diesel-async` dependency or the other
backend; only `async` enables `diesel-async`.

Amended by ADR-0006 (2026-12-21): the dependency lines moved to Diesel 2.4 and
`diesel-async` 0.10 and the declared MSRV rose to Rust 1.88 so fresh
synchronous Diesel 2.4 consumers resolve. The feature wiring and public feature
names in this decision are unchanged; see
[ADR 0006](adr-0006-diesel-2-4-and-diesel-async-0-10.md) for the amended
contract.

## Date

2026-12-08.

## Context and problem statement

`diesel-cte-ext` supports Diesel's PostgreSQL and SQLite backends and an
optional asynchronous layer built on `diesel-async`. The `diesel-async`
dependency declaration hard-coded
`features = ["postgres", "sqlite", "tokio", "async-connection-wrapper"]`, and
the `postgres` and `sqlite` features named `diesel-async/<backend>` strongly.
Enabling either backend therefore activated the optional dependency and
compiled both backends, so a PostgreSQL-only consumer also built SQLite and
`libsqlite3-sys`, and a synchronous consumer built the Tokio stack. The
question was how to let consumers select a backend and the async layer
independently without changing the default feature set or raising the declared
Rust 1.86 minimum supported Rust version (MSRV).

## Decision drivers

- A PostgreSQL-only consumer must not compile SQLite or its native client.
- A SQLite-only consumer must not compile `pq-sys` or `tokio-postgres`.
- A synchronous consumer must not compile `diesel-async`.
- `async` must remain the single opt-in for asynchronous connections.
- The default feature set must stay `["sqlite", "postgres"]`.
- The solution must use Cargo features only, with no new dependency.

## Requirements

### Functional requirements

- Selecting one backend must enable that Diesel backend only.
- Selecting `async` with a backend must enable that `diesel-async` backend
  only.
- The synchronous and combined async/backend implementation gates in
  `src/connection_ext.rs` and `src/cte.rs` must keep their current meaning.

### Technical requirements

- The feature syntax must be available on Rust 1.86 (Cargo 1.60 or newer).
- The crate must publish no new runtime dependency.
- The change must be provable with isolated downstream builds, because the
  repository's dev-dependencies enable both backends and mask leaks.

## Options considered

### Option A: Keep strong dependency features and disable `diesel-async` defaults

The status quo. `default-features = false` on `diesel-async` does not help
because the strong `diesel-async/<backend>` reference still activates the
optional dependency, and the dependency declaration itself enables both
backends. Rejected because it cannot satisfy the isolation requirements.

### Option B: Use weak dependency features

Remove the hard-coded feature list from the `diesel-async` declaration, declare
`sqlite = ["diesel/sqlite", "diesel-async?/sqlite"]` and
`postgres = ["diesel/postgres", "diesel-async?/postgres"]`, and make `async`
the only feature that activates the dependency:

```toml
async = [
    "dep:diesel-async",
    "diesel-async/tokio",
    "diesel-async/async-connection-wrapper",
]
```

The `package?/feature` syntax applies the dependency feature only when another
feature has already enabled the optional dependency. Selected because it meets
every requirement with Cargo's own feature mechanism.

### Option C: Split each backend into its own crate

Publish `diesel-cte-ext-postgres` and `diesel-cte-ext-sqlite` crates that share
a core crate. Rejected as disproportionate: it changes the public package
layout and release process for a dependency-graph defect that feature wiring
already solves.

## Decision outcome

Use Option B. `diesel-async` remains an optional dependency with no features of
its own, each backend feature attaches the matching `diesel-async` backend only
when `async` is enabled, and `async` activates `diesel-async` with Tokio and
the async connection wrapper. The default feature set remains `sqlite` and
`postgres`.

## Consequences

- PostgreSQL-only and SQLite-only consumers no longer compile the other
  backend's native client or the async stack.
- `async` is now the only public feature that adds `diesel-async`; the
  implicit `diesel-async` feature name is gone because `async` uses
  `dep:diesel-async`.
- Consumers that relied on Cargo feature unification to obtain `diesel-async`
  or the other backend must declare `async` or the backend feature explicitly.
  This is recorded in the changelog.
- The downstream fixture matrix under `tests/feature_isolation/` proves the
  normal dependency graphs and executes a CTE through each selected connection.
  Its dependency-free `harness` package drives the matrix without building the
  root package's dev-dependencies.
- The `tests/feature_isolation/Cargo.lock` file is generated and must be
  refreshed when a fixture manifest or the root package version changes.

## Known risks and limitations

- Cargo feature unification can still enable extra features when several
  dependencies select them; the fixture matrix checks the features this crate
  controls, not unrelated parts of a consumer's graph.
- The weak dependency syntax requires Cargo 1.60; the declared MSRV of 1.86 is
  well above that floor.
- The fixtures add a separate lockfile and CI job to maintain. They are
  excluded from `cargo package`.

## Architectural rationale

The crate already treats backend support as a compile-time capability selected
by Cargo features. Using the resolver's weak and explicit dependency features
keeps that model, preserves additive feature semantics, and avoids introducing
a runtime or packaging abstraction for a build-time concern.

## Amendments

- 2026-12-21 (ADR 0006): Raised the dependency lines to Diesel 2.4 and
  `diesel-async` 0.10 and the declared MSRV to Rust 1.88. Cargo keeps the
  optional `diesel-async` Diesel requirement in the resolve graph when an
  enabled feature mentions it weakly, so a fresh synchronous Diesel 2.4
  consumer could not resolve against `diesel-async` 0.9's `diesel = "~2.3.9"`
  requirement. The weak backend references, the `async` feature, and the
  default feature set remain as decided here. The historical requirements above
  naming Rust 1.86 describe the original decision; the current MSRV is Rust
  1.88.

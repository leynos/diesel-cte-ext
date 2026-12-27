# Architectural decision record (ADR) 0005: Adopt pgtestkit for embedded PostgreSQL tests

## Status

Accepted on 2026-12-18. Adopt `pgtestkit` 0.9.0 as the dev-only embedded
PostgreSQL test harness, keep the shared-cluster architecture and Rust 1.86
library MSRV, and run PostgreSQL tests in a dedicated pull-request lane.

## Date

2026-12-18.

## Amendments

- On 2026-12-21, [ADR 0006](adr-0006-diesel-2-4-and-diesel-async-0-10.md)
  raised the library MSRV to Rust 1.88 for Diesel 2.4 and `diesel-async` 0.10.
  The references to Rust 1.86 in the status, context and consequences record
  the original decision. The library MSRV check now uses Rust 1.88.

## Context and problem statement

The PostgreSQL integration tests used `pg-embed-setup-unpriv` 0.6.3 and a
source-built `pg_worker`. The `pgtestkit` 0.9.0 release renames that package,
crate path and setup binary, requires `pg_worker` for every cluster lifecycle,
and supersedes the earlier per-invocation run-base workarounds with a derived
`PG_EMBED_ROOT` layout. Adopting it must keep the shared-cluster and
template-clone architecture from
[ADR 0001](adr-0001-adopt-shared-pg-embed-test-cluster.md), keep the harness a
dev-dependency only, and preserve the library's Rust 1.86 minimum supported
Rust version (MSRV).

This decision keeps the architecture of ADR 0001 and supersedes its retired
tooling and environment arrangements: the `pg-embed-setup-unpriv` dependency
and crate path, source-built `pg_worker` in `make test`, local ownership of
`PG_RUNTIME_DIR`, `PG_DATA_DIR` and `PG_PASSWORD`, and the feature-isolation
`prepare-embedded-postgres` setup helper and timezone-alias repair workaround.
`PG_EMBED_ROOT` replaces the per-run runtime and data directories. ADR 0001
remains unchanged as the historical decision record; this ADR is the governing
record for the implementation changes.

## Decision drivers

- Use the published, supported package name and import paths.
- Provision the `pg_worker` binary from the release archive matching the
  locked `pgtestkit` version and verify that alignment.
- Execute PostgreSQL tests in pull-request Continuous Integration (CI) outside
  `cfg(coverage)` and record the observed test count.
- Retire superseded harness workarounds rather than carrying them into the new
  dependency.
- Record documentation provenance and upstream findings in repository-owned
  documents.

## Options considered

- Keep `pg-embed-setup-unpriv` 0.6.3 and add local workarounds. Rejected: it
  preserves unsupported code and leaves the worker and CI gaps unaddressed.
- Adopt `pgtestkit` 0.9.0 as a dev-dependency, use its documented fixtures and
  injected-environment APIs where applicable, and remove the old run-base
  mechanisms. Selected.
- Use an unreleased checkout instead of the published crate. Rejected: the
  adoption must evaluate the published release.

## Decision outcome

`Cargo.toml` declares
`pgtestkit = { version = "0.9.0", features = ["diesel-support"] }` as a
dev-dependency. `tests/postgres_recursive.rs` uses
`pgtestkit::fixtures::shared_cluster_handle` and the root `BootstrapResult`,
`ClusterHandle` and `TemporaryDatabase` re-exports, keeps one shared cluster
per test process with a template-cloned database per test, and verifies Diesel's
`SET TIME ZONE 'UTC'` immediately after connection setup against a temporary
database whose default timezone is non-UTC.

`make prepare-pg-worker` requires a single `pgtestkit` version from
`cargo metadata --locked`, rejects missing or multiple root versions, checks
that every `pgtestkit` entry in the feature-isolation fixture lockfile resolves
that same version, serializes cache preparation with an exclusive lock, caches
that release archive in `target/pgtestkit-<version>` with `cargo binstall`, and
checks the sibling `pgtestkit --version` and a worker digest stamp before
atomically installing the archive's `pg_worker` to `PG_WORKER_PATH` (default
`target/pg_worker`, or a custom filename when overridden). The target delegates
version resolution to `scripts/resolve_pgtestkit_version.sh` and installation
and publication to `scripts/prepare_pg_worker.sh`. `make test` and
`make test-postgres` export `PG_EMBEDDED_WORKER` and
`PG_EMBED_ROOT=target/pg-embed`. The `postgres-tests` pull-request job runs
`make test-postgres` on `ubuntu-24.04`. The mutation testing workflow applies
its own single-version `Cargo.lock` check and ephemeral PATH installation
instead of the Make target's cache and lock; the developers' guide records the
differing guarantees and the reasons for the separate step. After merging the
feature-isolation gate from `main`, the `postgres-sync` and `postgres-async`
fixtures also use `pgtestkit` 0.9.0 and the same worker and derived root; the
former setup-only helper and timezone-alias repair workaround were removed.

The upstream users' and v0.9.0 migration guides are vendored from tag `v0.9.0`
at commit `30f421f5ffa9647fd730bff33cf708223d4b7815`, with provenance in
[`docs/pgtestkit-adoption-assessment.md`](../pgtestkit-adoption-assessment.md).
The superseded `pg-embed-setup-unpriv` guide is removed.

## Consequences

- `pgtestkit` stays out of the library's normal dependency graph; the library
  MSRV check remains on Rust 1.86.
- `pg_worker` has no version query at 0.9.0, so alignment uses the sibling
  `pgtestkit --version` binary and a digest stamp over the cached archive
  worker; upstream issue #522 tracks a direct query.
- A fresh resolver 2 lockfile must pin `smallvec 2.0.0-beta.4` to stay within
  the declared toolchain; upstream issue #523 tracks the resolution.
- The upstream guide's Ubuntu 26.04 gap was measured with the PostgreSQL
  17.11.0 archive. The current default 19.0.0 archive bundles `libxml2.so.2`
  and runs on Ubuntu 26.04 in a container check, but the verified PostgreSQL CI
  lane stays on `ubuntu-24.04` until upstream updates its host-image guidance.
- The `postgres-tests` job is required for real PostgreSQL coverage on pull
  requests; the coverage job still compiles those tests to zero tests.

## Update: 0.9.1 (2026-12-23)

The dependency, both feature-isolation fixtures and both lockfiles now use
`pgtestkit` 0.9.1. The decision stands, with these differences from the text
above:

- The `smallvec 2.0.0-beta.4` pin is gone. 0.9.1 no longer enables the YAML
  parser that needed it, which resolves upstream issue #523.
- The users' guide and the v0.9.0 migration guide are now vendored from tag
  `v0.9.1`, with the v0.9.1 upgrade note.
- The upstream guide now records Ubuntu 26.04 support for each PostgreSQL
  archive version. The PostgreSQL CI lane stays on `ubuntu-24.04`.

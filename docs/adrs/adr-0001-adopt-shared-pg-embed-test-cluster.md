# 0001. Adopt shared pg-embed test cluster

Status: Accepted

Amended by ADR-0004 (2026-12-18)

Date: 2026-06-25

## Y-Statement

In the context of PostgreSQL-backed integration tests for `diesel-cte-ext`,
facing slow per-test embedded cluster startup, duplicated bootstrap code, and
root-agent worker setup that should be explicit, this project adopts one
`pg-embed-setup-unpriv` shared embedded PostgreSQL cluster per test process,
accessed through `test_support::shared_cluster_handle()`, plus per-test
`TemporaryDatabase` values cloned from a template database, and against per-test
`TestCluster::new()`, local ownership of `PG_RUNTIME_DIR`, `PG_DATA_DIR`, and
`PG_PASSWORD`, Rust test-code Cargo metadata parsing for `pg_worker`, copying
downstream custom shutdown wrappers, and an external PostgreSQL URL
abstraction, to achieve faster tests with database-level isolation and fewer
local lifecycle responsibilities, accepting that root workflows must prepare
`PG_EMBEDDED_WORKER` through Makefile or Continuous Integration tooling before
running tests directly.

## Consequences

- PostgreSQL integration tests reuse one upstream shared cluster handle and
  must create a unique `TemporaryDatabase` for every test that mutates state.
- `make test` is the supported local and Continuous Integration path because it
  builds the locked `pg_worker` binary and exports `PG_EMBEDDED_WORKER`.
- Direct `cargo test` remains available for unprivileged workflows, but root
  workflows that bypass `make test` must export `PG_EMBEDDED_WORKER` themselves.

## Amendments

- 2026-12-17: The harness dependency moved from `pg-embed-setup-unpriv` 0.6.3 to
  `pgtestkit` 0.9.0. The shared-cluster, template-clone and
  `PG_EMBEDDED_WORKER` decisions stand; fixture imports use
  `pgtestkit::fixtures::shared_cluster_handle`. Local `PG_RUNTIME_DIR`,
  `PG_DATA_DIR` and `PG_PASSWORD` ownership was retired in favour of the derived
  `PG_EMBED_ROOT` root and per-cluster data slots, and `make test` installs
  the locked release archive and verifies it instead of building `pg_worker`
  from source. Recorded in
  [ADR 0004](adr-0004-adopt-pgtestkit-0-9-0-for-embedded-postgresql-tests.md);
  see also
  [`docs/pgtestkit-adoption-assessment.md`](../pgtestkit-adoption-assessment.md).

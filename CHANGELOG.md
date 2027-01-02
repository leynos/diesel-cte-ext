# Changelog

## [Unreleased]

## [0.4.0]

### Fixed

- Restore Diesel's prepared-statement caching for cacheable `WithCte` queries.
  `WithCte` and `WithRecursive` keep their non-static query identity
  (`QueryId = ()`, `HAS_STATIC_QUERY_ID = false`) so runtime CTE names and
  column lists never share a cached statement, but `WithCte::walk_ast` no
  longer opts every statement out of the cache. Diesel 2.4 and `diesel-async`
  0.10 key non-static statements by rendered SQL and bind SQL types, so
  identical SQL with distinct bind types keeps separate entries and uncacheable
  constituent fragments still bypass the cache. The SQLite and PostgreSQL
  regression suites cover cache reuse, alternating runtime column lists,
  distinct bind types, raw-SQL bypass, asynchronous wrappers and bounded
  property sequences.

### Added

- Add a SQLite linkage troubleshooting section to the
  [v0.4.0 migration guide](docs/v0-4-0-migration-guide.md), covering system
  versus bundled SQLite, static-archive configuration, how to verify the linked
  library and the scope of the bundled-copy advisory.
- Extend the packaged-consumer gate and its `packaged-consumer` CI job to five
  fresh resolver-2 consumers: system SQLite, bundled SQLite, synchronous
  PostgreSQL, asynchronous SQLite and asynchronous PostgreSQL. Each case
  validates its resolved Diesel 2.4 / `diesel-async` 0.10 dependency graph and
  executes a minimal recursive CTE through the selected synchronous or
  asynchronous connection path. The PostgreSQL fixtures require the disposable
  test service named by `PACKAGED_CONSUMER_POSTGRES_URL`.

### Requirements

- v0.4.0 final retains the requirements introduced in `0.4.0-beta1`:
  `diesel-cte-ext` 0.4.0 requires Rust 1.88, Diesel 2.4 and, for asynchronous
  connections, `diesel-async` 0.10 with the explicit `async` feature. The
  `sqlite` and `postgres` backend features remain independently selectable and
  the default feature set remains `["sqlite", "postgres"]`. See the
  [migration guide](docs/v0-4-0-migration-guide.md) and the prerelease entries
  below for the changes introduced during the beta.

## [0.4.0-beta1]

### Breaking changes

- Upgrade to Rust 1.88 and Diesel 2.4. Async consumers need `diesel-async`
  0.10 and the explicit `async` feature. Backend features no longer activate
  the optional async dependency. The
  [migration guide](docs/v0-4-0-migration-guide.md) shows the exact beta
  requirement and backend combinations.

### Contributors

- Thanks to @yasuomaidana for identifying the dependency-resolution problem,
  investigating its consequences for SQLite consumers and contributing a
  [proposed fix](https://github.com/leynos/diesel-cte-ext/pull/227).

### Fixed

- Stop `WithCte` reporting a static query ID. Its SQL depends on the runtime
  CTE name and column list, so Diesel's prepared-statement cache could run the
  statement prepared for an earlier `with_cte` query of the same type and
  return wrong rows
  ([#195](https://github.com/leynos/diesel-cte-ext/issues/195)).

### Added

- Declare `rust-version = "1.88"`, the lowest Rust release that builds the
  library with its locked dependencies. Diesel 2.4 and `diesel-async` 0.10
  require Rust 1.88, and Cargo applies the declaration to the whole package. CI
  checks the library on that release with the `msrv` job. This is the library's
  minimum supported Rust version and is separate from the contributor toolchain
  pinned in `rust-toolchain.toml`.

### Changed

- Make the `postgres` and `sqlite` features independently selectable. Neither
  backend feature activates the optional `diesel-async` dependency or the other
  backend, so PostgreSQL-only consumers can use
  `default-features = false, features = ["postgres"]` without compiling SQLite
  or the async stack. `async` is now the only feature that adds `diesel-async`
  and it enables only the selected backend. Consumers that previously relied on
  Cargo feature unification to obtain `diesel-async` or the other backend
  should declare the `async` or backend feature explicitly
  ([#204](https://github.com/leynos/diesel-cte-ext/issues/204)). See the
  [migration guide](docs/v0-4-0-migration-guide.md).
- Adopt `pgtestkit` 0.9.1 as the dev-only embedded PostgreSQL test harness,
  replacing `pg-embed-setup-unpriv` 0.6.3. Test runs use
  `PG_EMBED_ROOT=target/pg-embed`; `make prepare-pg-worker` installs the locked
  release worker under `target/` with a lock and atomic publication;
  `make test-postgres` and a pull-request `postgres-tests` lane run the
  PostgreSQL tests outside coverage. The feature-isolation fixtures use
  `pgtestkit` 0.9.1 and the same worker and derived root, retiring the
  `prepare-embedded-postgres` helper and timezone-alias workaround. The
  mutation testing workflow no longer pins `PG_PASSWORD`; the `PG_PASSWORD`
  environment variable remains supported by `pgtestkit`. The `PG_RUNTIME_DIR`
  and `PG_DATA_DIR` run-base variables are retired.
- Require Diesel 2.4 and use `diesel-async` 0.10 for the optional `async`
  feature. Cargo keeps an optional dependency's Diesel requirement in the
  resolve graph when a weak optional feature references it, so a fresh
  synchronous consumer requiring Diesel `~2.4.0` could not resolve while
  `diesel-async` 0.9 required `diesel = "~2.3.9"`. The new dependency line
  aligns both requirements while synchronous normal graphs still omit
  `diesel-async`. CTE query types now implement Diesel 2.4's
  `RunQueryDslSupport` marker so synchronous and asynchronous `RunQueryDsl`
  continue to work. The package MSRV rises to Rust 1.88. The
  `make test-packaged-consumer` gate and `packaged-consumer` CI job package the
  exact candidate archive and qualify fresh resolver-2 SQLite (system and
  bundled) and PostgreSQL consumers. See
  [ADR 0006](docs/adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md).

## [0.1.2] - 2026-07-21

### Changed

- Bump `pg-embed-setup-unpriv` from 0.5.1 to 0.5.2, raising the pinned Rust
  toolchain to 1.94.0 to satisfy the new transitive minimum supported Rust
  version
  ([`97ad776`](https://github.com/leynos/diesel-cte-ext/commit/97ad776573250b8e28f81d28939f368368ee33b0)).

## [0.1.1] - 2026-06-25

### Changed

- Document the `pg-embed-setup-unpriv` 0.5.1 test dependency introduced by
  [`302d156`](https://github.com/leynos/diesel-cte-ext/commit/302d156361161fd73310926dcef6513b41f7b393),
  including root-safe embedded PostgreSQL setup guidance for sandboxed agentic
  development.

[0.1.2]: https://github.com/leynos/diesel-cte-ext/commit/97ad776573250b8e28f81d28939f368368ee33b0
[0.1.1]: https://github.com/leynos/diesel-cte-ext/commit/302d156361161fd73310926dcef6513b41f7b393

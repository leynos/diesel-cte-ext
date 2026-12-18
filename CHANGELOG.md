# Changelog

## [Unreleased]

### Changed

- Adopt `pgtestkit` 0.9.0 as the dev-only embedded PostgreSQL test harness,
  replacing `pg-embed-setup-unpriv` 0.6.3. Test runs use
  `PG_EMBED_ROOT=target/pg-embed`; `make prepare-pg-worker` installs the locked
  release worker under `target/` with a lock and atomic publication;
  `make test-postgres` and a pull-request `postgres-tests` lane run the
  PostgreSQL tests outside coverage. The mutation testing workflow no longer
  pins `PG_PASSWORD`; the `PG_PASSWORD` environment variable remains supported
  by `pgtestkit`. The `PG_RUNTIME_DIR` and `PG_DATA_DIR` run-base variables are
  retired.

### Fixed

- Stop `WithCte` reporting a static query ID. Its SQL depends on the runtime
  CTE name and column list, so Diesel's prepared-statement cache could run the
  statement prepared for an earlier `with_cte` query of the same type and
  return wrong rows
  ([#195](https://github.com/leynos/diesel-cte-ext/issues/195)).

### Added

- Declare `rust-version = "1.86"`, the lowest Rust release that builds the
  library with its locked dependencies. CI checks the library on that release
  with the `msrv` job. This is the library's minimum supported Rust version and
  is separate from the contributor toolchain pinned in `rust-toolchain.toml`.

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

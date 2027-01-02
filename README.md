# diesel-cte-ext

[![Ask DeepWiki](https://deepwiki.com/badge.svg)](
https://deepwiki.com/leynos/diesel-cte-ext)

A cheerful toolkit for building recursive and non-recursive Common Table
Expressions (CTEs) on top of Diesel. The helpers wrap the boilerplate needed to
assemble `WITH` blocks, keep column metadata tidy, and work with both blocking
and async Diesel connections.

## Highlights

- Friendly builders for `WITH` and `WITH RECURSIVE` queries via
  `RecursiveCTEExt`, including both `UNION ALL` and `UNION` recursive modes.
- Column helpers (`columns!` and `table_columns!`) that marry runtime names to
  compile-time Diesel metadata.
- Async-ready: enable the `async` feature to extend the helpers to
  `diesel_async` connections.
- Battle-tested Postgres integration tests powered by `pgtestkit`, so CI agents
  without root privileges can still run the suite end-to-end.

## Quick start

The v0.4.0 release requires Diesel 2.4 and Rust 1.88. Pin the exact release in
your `Cargo.toml`.

<!-- tested-example: readme-dependency -->
```toml
[dependencies]
diesel = { version = "2.4", default-features = false, features = ["postgres"] }
diesel-cte-ext = { version = "=0.4.0", default-features = false, features = [
    "postgres",
] }
```

Build a recursive query:

<!-- tested-example: readme-series -->
```rust,no_run
use diesel::{dsl::sql, pg::PgConnection, sql_types::Integer, RunQueryDsl};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

fn five_high(mut conn: PgConnection) -> diesel::QueryResult<Vec<i32>> {
    conn.with_recursive(
        "series",
        &["n"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT n + 1 FROM series WHERE n < 5"),
            sql::<Integer>("SELECT n FROM series"),
        ),
    )
    .load(&mut conn)
}
```

Use `with_recursive_not_all` when you want recursive deduplication at the CTE
level (`UNION`) instead of `UNION ALL`:

<!-- tested-example: readme-graph -->
```rust,no_run
use diesel::{dsl::sql, pg::PgConnection, sql_types::Integer, RunQueryDsl};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

fn reachable(mut conn: PgConnection) -> diesel::QueryResult<Vec<i32>> {
    conn.with_recursive_not_all(
        "graph",
        &["node_id"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT target_id FROM edges INNER JOIN graph ON source_id = node_id"),
            sql::<Integer>("SELECT node_id FROM graph ORDER BY node_id"),
        ),
    )
    .load(&mut conn)
}
```

Wrap Diesel expressions for the seed, step, or body fragments using the macro
helpers when you need to inline SQL snippets:

<!-- tested-example: readme-fragments -->
```rust,no_run
use diesel::{dsl::sql, sql_types::Integer};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts, cte_query, seed_query, step_query};

let parts = RecursiveParts::new(
    seed_query!(sql::<Integer>("SELECT 1")),
    step_query!(sql::<Integer>("SELECT n + 1 FROM series")),
    cte_query!(sql::<Integer>("SELECT n FROM series")),
);
```

See `docs/users-guide.md` for a fuller tour, including trait diagrams and
advanced builder patterns.

## Examples

Run the ready-to-go examples after enabling the relevant backend feature:

<!-- tested-example: readme-examples -->
```bash
cargo run --example sqlite_fibonacci
cargo run --example sqlite_directory
cargo run --example sqlite_dsl_recursive
```

These examples use in-memory SQLite so they are quick to run repeatedly.
`sqlite_dsl_recursive` builds the recursive CTE through Diesel's typed DSL
rather than raw SQL fragments.

## Testing

This repository ships a `Makefile` that drives formatting, linting, and tests
with the strict flags configured in `Cargo.toml`:

<!-- tested-example: readme-gates -->
```bash
make check-fmt
make lint
make test
```

`make lint` first runs `make interrogate`, which needs
[`uv`](https://docs.astral.sh/uv/) and requires a docstring on every Python
definition under `scripts` and `tests`.

The library requires Rust 1.88 for Diesel 2.4, including synchronous builds.

Building the suite requires **Rust 1.99.1 or newer** (pinned in
`rust-toolchain.toml`). The dev-only `pgtestkit` test dependency and its
`postgresql_embedded` and `sqlx` dependencies declare a Rust 1.94 floor; the
repository pin is higher.

`make test` spins up an embedded PostgreSQL instance via `pgtestkit`. The
helper provisions a cached PostgreSQL installation, prepares a per-cluster
password file, and reuses one shared cluster while each test receives an
isolated temporary database. No manual Postgres installation is required.

Have fun composing queries!

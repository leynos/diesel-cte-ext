# User guide

This guide explains how to compose Common Table Expressions (CTEs) with
`diesel-cte-ext`, configure features, and exercise the crate inside automated
suites. Follow the documentation style guide in
`docs/documentation-style-guide.md` when extending this file.

## Overview

`diesel-cte-ext` adds two ergonomic layers on top of Diesel:

- the `RecursiveCTEExt` trait, which exposes `with_cte` and `with_recursive`
  constructors on synchronous and async connection types, plus
  `with_recursive_not_all` for recursive `UNION` behaviour;
- the `Columns` utilities that keep runtime column names aligned with Diesel's
  compile-time type metadata.

The crate works with Diesel 2.4's SQLite and PostgreSQL backends out of the
box. Enable the `async` feature for `diesel_async` connections.

## Feature flags

| Feature    | Purpose                                                       |
| ---------- | ------------------------------------------------------------- |
| `sqlite`   | Enables Diesel's SQLite backend integration.                  |
| `postgres` | Enables Diesel's PostgreSQL backend integration.              |
| `async`    | Adds `diesel_async` support for the selected backend feature. |

The backend features are independent. Selecting `postgres` does not compile
SQLite, `libsqlite3-sys`, or the async stack, and selecting `sqlite` does not
compile `pq-sys` or `tokio-postgres`. The default feature set remains
`["sqlite", "postgres"]`, so existing consumers keep both synchronous backends.

`async` is the only feature that activates the optional `diesel-async`
dependency. When it is combined with `postgres` or `sqlite`, the matching
`diesel-async` backend is enabled. A consumer that previously relied on a
backend feature enabling `diesel-async` incidentally, through Cargo feature
unification, should add `async` explicitly.

The optional dependency uses the Diesel 2.4 line (`diesel-async` 0.10). Cargo
keeps that optional dependency's Diesel requirement in the resolve graph even
when a synchronous build omits `diesel-async` from its normal dependency tree,
so keeping the two dependencies aligned lets fresh synchronous consumers
require Diesel `~2.4.0` without a resolver conflict. The choice and its
consequences are recorded in
[ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md).

### Selecting a single backend

Declare Diesel 2.4 directly in the consumer project with the matching backend
feature. Importing `diesel_async` also requires a direct `diesel-async` 0.10
dependency with that backend enabled. The examples below select the
`diesel-cte-ext` integration for that existing Diesel project.

Use `default-features = false` with the backend you need. The published 0.3.0
release predates this selection: it still enables both backends through
`diesel-async`, so a `version = "0.3"` requirement can resolve to the old
behaviour. The v0.4.0 release requires Diesel 2.4 and Rust 1.88. Pin the
release explicitly for a migration trial. The following example selects
PostgreSQL only.

<!-- tested-example: guide-postgres -->
```toml
[dependencies.diesel-cte-ext]
version = "=0.4.0"
default-features = false
features = ["postgres"]
```

SQLite-only:

<!-- tested-example: guide-sqlite -->
```toml
[dependencies.diesel-cte-ext]
version = "=0.4.0"
default-features = false
features = ["sqlite"]
```

Add `"async"` to either list when the consumer also needs `diesel_async`
connections for that backend. Consumers upgrading from 0.3.0 should follow the
[migration guide](v0-4-0-migration-guide.md). The rationale and rejected
alternatives for the backend split are recorded in
[ADR 0004](adrs/adr-0004-independent-diesel-backend-features.md), and the
Diesel 2.4 and `diesel-async` 0.10 upgrade is recorded in
[ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md).

## Minimum supported Rust version

`diesel-cte-ext` declares `rust-version = "1.88"` in `Cargo.toml`: the lowest
Rust release that builds the library with its locked dependencies (Diesel 2.4
and `diesel-async` 0.10 both require Rust 1.88). A project that depends on the
crate needs a toolchain of at least that release. Release notes record any
change to the floor. The repository's CI checks the library on that toolchain,
and the contributor toolchain pinned in `rust-toolchain.toml` is a separate,
newer release (see the developer guide).

The examples in this document assume the default feature set (`sqlite` +
`postgres`); the asynchronous snippets also need `async`. Consumers selecting a
single backend should adapt the dependency example above.

## Building non-recursive CTEs

Use `with_cte` to create a single `WITH` block without a recursive step. Bundle
the CTE body and the consuming query using `CteParts::new` before passing them
to the helper.

<!-- tested-example: guide-names -->
```rust,no_run
use diesel::{dsl::sql, sqlite::SqliteConnection, sql_types::Text, Connection, RunQueryDsl};
use diesel_cte_ext::{CteParts, RecursiveCTEExt};

fn names() -> Result<Vec<String>, Box<dyn std::error::Error>> {
    let mut conn = SqliteConnection::establish(":memory:")?;
    Ok(conn.with_cte(
        "names",
        &["label"],
        CteParts::new(
            sql::<Text>("SELECT 'root' AS label UNION ALL SELECT 'child'"),
            sql::<Text>("SELECT label FROM names ORDER BY label"),
        ),
    )
    .load(&mut conn)?)
}
```

## Building recursive CTEs

Recursive queries delegate the three constituent fragments (seed, recursive
step, and final body) to a `RecursiveParts` struct. Each fragment can be a
normal Diesel query builder expression, so Diesel validates the AST at compile
time instead of leaving the CTE body as raw SQL.

<!-- tested-example: guide-parents -->
```rust,no_run
use diesel::{allow_tables_to_appear_in_same_query, pg::PgConnection, prelude::*, table};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

fn parent_category_ids(
    conn: &mut PgConnection,
    category_id: i64,
) -> diesel::QueryResult<Vec<i64>> {
    table! {
        categories (id) {
            id -> BigInt,
            parent_category_id -> Nullable<BigInt>,
        }
    }

    table! {
        parents (id) {
            id -> Nullable<BigInt>,
        }
    }

    allow_tables_to_appear_in_same_query!(categories, parents);

    conn.with_recursive_not_all(
        "parents",
        &["id"],
        RecursiveParts::new(
            categories::table
                .select(categories::parent_category_id)
                .filter(categories::id.eq(category_id)),
            categories::table
                .select(categories::parent_category_id)
                .inner_join(
                    parents::table.on(parents::id.assume_not_null().eq(categories::id)),
                ),
            parents::table
                .select(parents::id.assume_not_null())
                .filter(parents::id.is_not_null())
                .order(parents::id.desc()),
        ),
    )
    .load(conn)
}
```

`with_recursive` renders a recursive `UNION ALL`. Use `with_recursive_not_all`
when the recursive term should deduplicate at each iteration using `UNION`, as
shown above.

Async connections receive the same helpers once the `async` feature is enabled:

<!-- tested-example: guide-async -->
```rust,no_run
use diesel::{allow_tables_to_appear_in_same_query, prelude::*, table};
use diesel_async::{AsyncPgConnection, RunQueryDsl};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

async fn parent_category_ids_async(
    conn: &mut AsyncPgConnection,
    category_id: i64,
) -> diesel::QueryResult<Vec<i64>> {
    table! {
        categories (id) {
            id -> BigInt,
            parent_category_id -> Nullable<BigInt>,
        }
    }

    table! {
        parents (id) {
            id -> Nullable<BigInt>,
        }
    }

    allow_tables_to_appear_in_same_query!(categories, parents);

    conn.with_recursive_not_all(
        "parents",
        &["id"],
        RecursiveParts::new(
            categories::table
                .select(categories::parent_category_id)
                .filter(categories::id.eq(category_id)),
            categories::table
                .select(categories::parent_category_id)
                .inner_join(
                    parents::table.on(parents::id.assume_not_null().eq(categories::id)),
                ),
            parents::table
                .select(parents::id.assume_not_null())
                .filter(parents::id.is_not_null())
                .order(parents::id.desc()),
        ),
    )
    .load(conn)
    .await
}
```

## Prepared-statement caching

Cacheable `WithCte` and `WithRecursive` queries use Diesel's prepared-statement
cache on the connection they run on. The extension adds no cache, cache key, or
global state of its own: caching follows Diesel's normal query-fragment
contract, so typed expressions such as `Bound` and `SelectStatement` remain
cacheable, while a fragment that marks itself unsafe to cache, such as
`SqlLiteral` from `diesel::dsl::sql`, opts the whole statement out.

Both CTE builders report a non-static query identity (`QueryId = ()` and
`HAS_STATIC_QUERY_ID = false`). Their SQL depends on runtime values that the
Rust type does not capture: the CTE name, the runtime column list, and, for
recursive CTEs, whether the recursive term uses `UNION` or `UNION ALL`. On
Diesel 2.4 and `diesel-async` 0.10, Diesel therefore keys a non-static cached
statement by both rendered SQL and bind SQL types. Alternating runtime CTE
names or column lists cannot reuse an incompatible prepared statement, and two
queries with identical rendered SQL but different bind types receive separate
entries. The decision and its safeguards are recorded in
[ADR 0008](adrs/adr-0008-delegate-prepared-statement-cacheability.md), with
implementation details in the
[developer guide](developers-guide.md#prepared-statement-caching).

## DSL-built CTEs

When a recursive step references the CTE itself, declare a `table!` schema
whose name and columns match the CTE. Then allow that synthetic CTE table to
appear beside the base table so Diesel can type-check the join used by the
recursive step.

<!-- tested-example: guide-dsl -->
```rust,no_run
use diesel::{allow_tables_to_appear_in_same_query, prelude::*, table};
use diesel_cte_ext::RecursiveParts;

table! {
    categories (id) {
        id -> Integer,
        parent_category_id -> Nullable<Integer>,
    }
}

table! {
    parents (id) {
        id -> Nullable<Integer>,
    }
}

allow_tables_to_appear_in_same_query!(categories, parents);

let parts = RecursiveParts::new(
    categories::table
        .select(categories::parent_category_id)
        .filter(categories::id.eq(4)),
    categories::table
        .select(categories::parent_category_id)
        .inner_join(parents::table.on(parents::id.assume_not_null().eq(categories::id))),
    parents::table
        .select(parents::id.assume_not_null())
        .filter(parents::id.is_not_null())
        .order(parents::id.desc()),
);
```

Pass those parts to `with_recursive` or `with_recursive_not_all` with the same
CTE name and column list used by the synthetic schema. The construction also
works with `diesel-async`; call `get_results(...).await` or `load(...).await`
on the async connection instead of shipping a separate query shape.

## Defining the search order

Set the search order of recursive CTEs (breadth or depth first) by chaining
`with_search` onto `with_recursive` or `with_recursive_not_all`. Pass a single
column name or a static list of column names to control the `SEARCH ... BY`
ordering expression.

`with_search` is PostgreSQL-only. The builder remains available on recursive
queries created by `with_recursive` or `with_recursive_not_all`, but `walk_ast`
rejects a searched recursive CTE for SQLite and other non-PostgreSQL backends
with `QueryBuilderError` instead of emitting unsupported
`SEARCH ... BY ... SET` syntax.

<!-- tested-example: guide-search -->
```rust,no_run
use diesel::{dsl::sql, pg::PgConnection, sql_types::Integer, RunQueryDsl};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts, SearchStyle};

fn reachable_nodes(conn: &mut PgConnection) -> diesel::QueryResult<Vec<i32>> {
    conn.with_recursive_not_all(
        "graph",
        &["node_id"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>(concat!(
            "SELECT edges.target_id FROM edges ",
            "INNER JOIN graph ON edges.source_id = graph.node_id"
            )),
            sql::<Integer>("SELECT node_id FROM graph ORDER BY ordercol"),
        ),
    ).with_search(SearchStyle::DepthFirst, &["node_id"], "ordercol")
        .load(conn)
}
```

## Column helpers

Manual column lists are easy to mistype, especially when a recursive step spans
multiple tables. The `columns!` macro accepts individual column paths and emits
both the runtime names and the tuple of Diesel column types. Use
`table_columns!` to refer to a Diesel table definition and capture every column
in declaration order.

<!-- tested-example: guide-columns -->
```rust
use diesel_cte_ext::{columns, table_columns, Columns};

diesel::table! {
    employees (id) {
        id -> Integer,
        manager_id -> Integer,
    }
}

let manager_columns: Columns<(employees::id, employees::manager_id)> =
    columns!(employees::id, employees::manager_id);
let full_table = table_columns!(employees::table);
```

## Macro helpers for inline fragments

Use `cte_query!`, `seed_query!`, and `step_query!` to wrap ad-hoc Diesel
expressions before passing them into `RecursiveParts::new`. The macros keep the
fragments strongly typed whilst avoiding manual `QueryPart` construction and
make the exported helpers more visible when developers scan the module surface.

<!-- tested-example: guide-fragments -->
```rust,no_run
use diesel::{dsl::sql, sql_types::Integer};
use diesel_cte_ext::{RecursiveParts, cte_query, seed_query, step_query};

let parts = RecursiveParts::new(
    seed_query!(sql::<Integer>("SELECT 1")),
    step_query!(sql::<Integer>("SELECT n + 1 FROM series")),
    cte_query!(sql::<Integer>("SELECT n FROM series")),
);
```

## Testing with `pgtestkit`

The PostgreSQL integration tests use `pgtestkit` to run embedded PostgreSQL
without requiring a system PostgreSQL service. A test process starts one shared
embedded cluster handle, and each PostgreSQL test receives its own temporary
database cloned from a template. This keeps database state isolated without
paying the cost of starting a new server for every test.

Use `make test` for the normal workflow. The PostgreSQL test recipes run
`prepare-pg-worker`, which caches the release archive matching the locked
`pgtestkit` version in `target/pgtestkit-<version>` under an exclusive lock,
verifies that version and the archive worker digest, and atomically copies
`pg_worker` to `PG_WORKER_PATH` (by default `target/pg_worker`). It also
rejects missing or multiple `pgtestkit` versions in the root workspace's locked
metadata, and any missing, multiple or mismatching entry in the
feature-isolation fixture lockfile, before installing or publishing a worker.
The recipes then export `PG_EMBEDDED_WORKER` and
`PG_EMBED_ROOT=target/pg-embed`. Under that project-local derived root,
`pgtestkit` creates a shared install tree and a per-cluster data slot with its
own lock and password file, sweeps slots whose owner has exited, and isolates
concurrent test processes. Override `PG_EMBED_ROOT` to place the root
elsewhere, or override `PG_WORKER_PATH` to place the worker under another
filename; the verified archive worker is installed at that exact path.
`make test-postgres` runs only the PostgreSQL integration tests through the
same worker and root setup.

Every `pgtestkit` cluster lifecycle, including unprivileged runs, launches
`pg_worker`. When bypassing `make test`, run `make prepare-pg-worker` first and
either put `target` on `PATH` or set
`PG_EMBEDDED_WORKER="$PWD/target/pg_worker"`. `make prepare-pg-worker` requires
`cargo-binstall`, `flock` and network access on a first run; later runs reuse
the verified versioned cache in `target/` and replace a missing, non-executable
or differing destination worker. Concurrent preparations serialize on the
release lock file in `target/`, and a termination signal during installation
stops the recipe before verification or publication.

On Ubuntu 26.04, support depends on the PostgreSQL archive. The vendored
upstream `pgtestkit` users' guide records 18.6.1 and 19.0.0 as verified,
because they bundle `libxml2.so.2` and `libgssapi_krb5.so.2`, and 17.11.0 and
18.6.0 as unsupported. The pull-request PostgreSQL lane runs on `ubuntu-24.04`.
See [ADR 0005](adrs/adr-0005-adopt-pgtestkit-for-embedded-postgresql-tests.md)
and the [adoption assessment](pgtestkit-adoption-assessment.md).

The suite deliberately does not use an external PostgreSQL test URL. Embedded
PostgreSQL keeps local, Continuous Integration, and sandboxed agent runs on the
same lifecycle and authentication path, which makes failures easier to
reproduce across environments.

### Build standard

Development builds (`make test`, `make lint`, `make typecheck` and the debug
build) use the `mold` linker on Linux (the parallel frontend flag is
nightly-only, and this repository pins a stable toolchain). Install `mold`
before building on Linux: the configuration names it, so a build without it
fails at link time.

The flags live in `.cargo/config.toml`, but Cargo applies exactly one
`rustflags` source and an assigned `RUSTFLAGS` replaces every configuration
source. The Makefile therefore restates the flags in each recipe and keeps any
`RUSTFLAGS` you set, appending the standard flags after yours. Two builds are
held out on purpose: the coverage build assigns its own flags, because a
measurement should not depend on the fast flags, and the release build.
`make release` keeps your `RUSTFLAGS` and names neither fast flag, so a shipped
artefact links with the platform linker. A bare `cargo build --release` is
different: it takes the configuration's flags unless you assign `RUSTFLAGS`
yourself, for example `RUSTFLAGS="" cargo build --release`.

Cranelift is not adopted; the developers' guide records the measurement and the
reason. See [ADR 0003](adrs/adr-0003-rust-build-standard.md) for the reasoning.

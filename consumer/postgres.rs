//! Fresh-consumer canary: build a recursive CTE for `PostgreSQL`.
//!
//! It covers the `postgres` and `async-postgres` feature sets. There is no server
//! here, so the query is compiled and linked, not run.
//!
//! The `fresh-consumer` check builds this program in a new workspace, against the
//! packaged crate, at the declared `rust-version` and with freshly resolved
//! dependencies, so it may use only the public API. It needs no network,
//! credential or fixture, and fails by not compiling or by a failed assertion.

use diesel::{RunQueryDsl, dsl::sql, pg::PgConnection, sql_types::Integer};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

fn sequence(conn: &mut PgConnection) -> diesel::QueryResult<Vec<i32>> {
    conn.with_recursive(
        "t",
        &["n"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
            sql::<Integer>("SELECT n FROM t ORDER BY n"),
        ),
    )
    .load(conn)
}

fn main() {
    let query: fn(&mut PgConnection) -> diesel::QueryResult<Vec<i32>> = sequence;
    std::hint::black_box(query);
}

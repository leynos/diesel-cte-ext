//! Without `async`, recursive CTE calls on both synchronous connections still
//! compile.

use diesel::{dsl::sql, pg::PgConnection, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Builds a recursive CTE on `PgConnection`, which must compile without
/// `async`.
fn call_pg_recursive_cte(conn: &PgConnection) {
    let _query = conn.with_recursive(
        "series",
        &["n"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT n + 1 FROM series WHERE n < 10"),
            sql::<Integer>("SELECT n FROM series ORDER BY n"),
        ),
    );
}

/// Builds a recursive CTE on `SqliteConnection`, which must compile
/// without `async`.
fn call_sqlite_recursive_cte(conn: &SqliteConnection) {
    let _query = conn.with_recursive(
        "series",
        &["n"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT n + 1 FROM series WHERE n < 10"),
            sql::<Integer>("SELECT n FROM series ORDER BY n"),
        ),
    );
}

/// Runs the compile-pass fixture.
fn main() {}

//! With only `postgres` selected, a recursive CTE call on `SqliteConnection`
//! must not compile.

use diesel::{dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Attempts a recursive CTE call on `SqliteConnection`, which must fail
/// because only `postgres` is selected.
fn call_recursive_cte(conn: &SqliteConnection) {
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

/// Runs the compile-fail fixture.
fn main() {}

//! With only `sqlite` selected, a recursive CTE call on `SqliteConnection`
//! compiles, so the compile-fail case cannot fail for an unrelated reason.

use diesel::{dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Builds a recursive CTE on `SqliteConnection`, which must compile.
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

/// Runs the compile-pass fixture.
fn main() {}

//! Compile a recursive CTE load on a matching SQLite connection.
//!
//! Let `tests/trybuild.rs` check the public load bounds without a live database.

use diesel::{RunQueryDsl, dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Loads the ordered sequence `[1, 2, 3, 4, 5]` through a recursive CTE.
///
/// # Errors
///
/// Returns a Diesel error when the query fails to execute.
pub fn recursive_sequence(conn: &mut SqliteConnection) -> diesel::QueryResult<Vec<i32>> {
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

/// Checks that SQLite recursive loads compile without opening a connection.
fn main() {}

//! Downstream fixture proving that `sqlite` alone selects SQLite.
//!
//! The manifest declares `diesel` without backend features, so
//! `SqliteConnection` and the `RecursiveCTEExt` implementation for it must
//! become available through `diesel-cte-ext`'s feature wiring alone.

use diesel::{RunQueryDsl, dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Builds and loads a recursive sequence over a synchronous SQLite connection.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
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

#[cfg(test)]
mod tests {
    //! Runtime proof against an in-memory SQLite database.

    use super::*;
    use diesel::Connection;
    use std::error::Error;

    #[test]
    fn sqlite_sync_cte_returns_sequence() -> Result<(), Box<dyn Error>> {
        let mut conn = SqliteConnection::establish(":memory:")?;

        let rows = recursive_sequence(&mut conn)?;
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive sequence rows");
        Ok(())
    }
}

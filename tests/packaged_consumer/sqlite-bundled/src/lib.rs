//! Fresh synchronous `SQLite` consumer with a bundled native library.
//!
//! This fixture repeats the baseline consumer with a direct `libsqlite3-sys`
//! requirement at `~0.39.0` and the `bundled` feature enabled. The dependency
//! graph check proves Cargo selected one bundled SQLite library, and the test
//! executes the recursive CTE against it.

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

#[cfg(test)]
mod tests {
    //! Runtime check of the public synchronous CTE API with bundled SQLite.
    use super::*;
    use diesel::Connection;

    #[test]
    fn recursive_sequence_returns_rows() -> Result<(), Box<dyn std::error::Error>> {
        let mut conn = SqliteConnection::establish(":memory:")?;
        let rows = recursive_sequence(&mut conn)?;
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive CTE rows");
        Ok(())
    }
}

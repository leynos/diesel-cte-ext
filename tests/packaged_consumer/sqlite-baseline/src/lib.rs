//! Fresh synchronous `SQLite` consumer used to qualify the packaged archive.
//!
//! The fixture selects only the `sqlite` backend and requires Diesel 2.4. It
//! serves as the baseline for checking that a new resolver-2 lockfile resolves
//! without the optional `diesel-async` dependency entering the normal build
//! graph.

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
    //! Runtime check of the public synchronous CTE API.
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

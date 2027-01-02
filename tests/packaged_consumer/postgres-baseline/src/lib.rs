//! Fresh synchronous `PostgreSQL` consumer used to qualify the packaged archive.
//!
//! The fixture selects only the `postgres` backend and requires Diesel 2.4. It
//! executes a minimal recursive CTE through `PgConnection` against the
//! disposable test database named by `PACKAGED_CONSUMER_POSTGRES_URL`, so a missing or
//! unreachable server fails the required gate.

use diesel::{RunQueryDsl, dsl::sql, pg::PgConnection, sql_types::Integer};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Loads the ordered sequence `[1, 2, 3, 4, 5]` through a recursive CTE.
///
/// # Errors
///
/// Returns a Diesel error when the query fails to execute.
pub fn recursive_sequence(conn: &mut PgConnection) -> diesel::QueryResult<Vec<i32>> {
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
    //! Runtime check of the public synchronous PostgreSQL CTE API.
    use super::*;
    use diesel::Connection;
    use std::error::Error;

    #[test]
    fn recursive_sequence_returns_rows() -> Result<(), Box<dyn Error>> {
        let database_url = std::env::var("PACKAGED_CONSUMER_POSTGRES_URL").map_err(|error| {
            format!("PACKAGED_CONSUMER_POSTGRES_URL must name the disposable PostgreSQL test database: {error}")
        })?;
        let mut conn = PgConnection::establish(&database_url)?;
        let rows = recursive_sequence(&mut conn)?;
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive CTE rows");
        Ok(())
    }
}

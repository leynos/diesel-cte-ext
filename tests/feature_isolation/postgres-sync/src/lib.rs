//! Downstream fixture proving that `postgres` alone selects PostgreSQL.
//!
//! The manifest declares `diesel` without backend features, so `PgConnection`
//! and the `RecursiveCTEExt` implementation for it must become available
//! through `diesel-cte-ext`'s feature wiring alone.

use diesel::{RunQueryDsl, dsl::sql, pg::PgConnection, sql_types::Integer};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Builds and loads a recursive sequence over a synchronous PostgreSQL
/// connection.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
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
    //! Runtime proof against the embedded PostgreSQL cluster.

    use super::*;
    use pg_embedded_setup_unpriv::test_support::shared_cluster_handle;
    use std::error::Error;

    #[test]
    fn postgres_sync_cte_returns_sequence() -> Result<(), Box<dyn Error>> {
        let cluster = shared_cluster_handle()?;
        let name = format!("feature_isolation_pg_sync_{}", std::process::id());
        let temp_db = cluster.temporary_database(name)?;
        let mut conn = cluster.connection().diesel_connection(temp_db.name())?;

        let rows = recursive_sequence(&mut conn)?;
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive sequence rows");
        Ok(())
    }
}

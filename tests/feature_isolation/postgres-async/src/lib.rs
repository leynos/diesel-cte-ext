//! Downstream fixture proving that `postgres` with `async` selects asynchronous
//! PostgreSQL only.
//!
//! The manifest leaves `diesel`, `diesel-async`, and `diesel-cte-ext` without
//! backend features except the `postgres` and `async` features on
//! `diesel-cte-ext`, so `AsyncPgConnection` must become available through that
//! feature wiring alone.

use diesel::{dsl::sql, sql_types::Integer};
use diesel_async::{AsyncPgConnection, RunQueryDsl};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Builds and loads a recursive sequence over an asynchronous PostgreSQL
/// connection.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
pub async fn recursive_sequence(conn: &mut AsyncPgConnection) -> diesel::QueryResult<Vec<i32>> {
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
    .await
}

#[cfg(test)]
mod tests {
    //! Runtime proof against the embedded PostgreSQL cluster.

    use super::*;
    use diesel_async::AsyncConnection;
    use pg_embedded_setup_unpriv::test_support::shared_cluster_handle;
    use std::error::Error;
    use tokio::runtime::Builder;

    #[test]
    fn postgres_async_cte_returns_sequence() -> Result<(), Box<dyn Error>> {
        let cluster = shared_cluster_handle()?;
        let name = format!("feature_isolation_pg_async_{}", std::process::id());
        let temp_db = cluster.temporary_database(name)?;
        let database_url = temp_db.url().to_owned();
        let runtime = Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()?;

        runtime.block_on(async move {
            let mut conn = AsyncPgConnection::establish(&database_url).await?;
            let rows = recursive_sequence(&mut conn).await?;
            assert_eq!(rows, [1, 2, 3, 4, 5], "recursive sequence rows");
            Ok::<_, Box<dyn Error>>(())
        })?;
        Ok(())
    }
}

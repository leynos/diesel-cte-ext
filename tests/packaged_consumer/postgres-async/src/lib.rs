//! Fresh asynchronous `PostgreSQL` consumer used to qualify the packaged archive.
//!
//! The fixture selects only the `postgres` backend plus the extension's
//! `async` feature, with `diesel` and `diesel-async` default features disabled.
//! It executes a minimal recursive CTE through `AsyncPgConnection` against the
//! disposable test database named by `PACKAGED_CONSUMER_POSTGRES_URL`.

use diesel::{dsl::sql, sql_types::Integer};
use diesel_async::{AsyncPgConnection, RunQueryDsl};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Loads the ordered sequence `[1, 2, 3, 4, 5]` through a recursive CTE.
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
    //! Runtime check of the public asynchronous PostgreSQL CTE API.
    use super::*;
    use diesel_async::AsyncConnection;
    use std::error::Error;

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn recursive_sequence_returns_rows() -> Result<(), Box<dyn Error>> {
        let database_url = std::env::var("PACKAGED_CONSUMER_POSTGRES_URL").map_err(|error| {
            format!("PACKAGED_CONSUMER_POSTGRES_URL must name the disposable PostgreSQL test database: {error}")
        })?;
        let mut conn = AsyncPgConnection::establish(&database_url).await?;
        let rows = recursive_sequence(&mut conn).await?;
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive CTE rows");
        Ok(())
    }
}

//! Fresh asynchronous `SQLite` consumer used to qualify the packaged archive.
//!
//! The fixture selects only the `sqlite` backend plus the extension's `async`
//! feature, with `diesel` and `diesel-async` default features disabled. It
//! executes a minimal recursive CTE through Diesel's asynchronous SQLite
//! wrapper and proves the packaged query builder works through that path.

use diesel::{dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_async::{RunQueryDsl, sync_connection_wrapper::SyncConnectionWrapper};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Loads the ordered sequence `[1, 2, 3, 4, 5]` through a recursive CTE.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
pub async fn recursive_sequence(
    conn: &mut SyncConnectionWrapper<SqliteConnection>,
) -> diesel::QueryResult<Vec<i32>> {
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
    //! Runtime check of the public asynchronous SQLite CTE API.
    use super::*;
    use diesel_async::AsyncConnection;

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn recursive_sequence_returns_rows() -> Result<(), Box<dyn std::error::Error>> {
        let mut conn = SyncConnectionWrapper::<SqliteConnection>::establish(":memory:").await?;
        let rows = recursive_sequence(&mut conn).await?;
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive CTE rows");
        Ok(())
    }
}

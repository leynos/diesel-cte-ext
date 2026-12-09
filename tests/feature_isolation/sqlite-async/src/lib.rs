//! Downstream fixture proving that `sqlite` with `async` selects asynchronous
//! SQLite only.
//!
//! The manifest leaves `diesel`, `diesel-async`, and `diesel-cte-ext` without
//! backend features except the `sqlite` and `async` features on
//! `diesel-cte-ext`, so `SyncConnectionWrapper<SqliteConnection>` must become
//! available through that feature wiring alone.

use diesel::{dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_async::{RunQueryDsl, sync_connection_wrapper::SyncConnectionWrapper};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Builds and loads a recursive sequence over Diesel's asynchronous SQLite
/// wrapper.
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
    //! Runtime proof against an in-memory SQLite database.

    use super::*;
    use diesel_async::AsyncConnection;

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn sqlite_async_cte_returns_sequence() {
        let mut conn = SyncConnectionWrapper::<SqliteConnection>::establish(":memory:")
            .await
            .expect("async SQLite wrapper");

        let rows = recursive_sequence(&mut conn)
            .await
            .expect("recursive sequence rows");
        assert_eq!(rows, [1, 2, 3, 4, 5], "recursive sequence rows");
    }
}

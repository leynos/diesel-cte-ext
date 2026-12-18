//! Downstream fixture proving the crate's default feature set.
//!
//! The dependency declaration deliberately leaves `default-features` alone, so
//! this fixture sees the published default backends. Its optional `async`
//! feature covers the default set plus async.

use diesel::{dsl::sql, pg::PgConnection, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

#[cfg(feature = "async")]
use diesel_async::{AsyncPgConnection, sync_connection_wrapper::SyncConnectionWrapper};

/// Builds and loads a recursive sequence over a synchronous PostgreSQL
/// connection.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
pub fn postgres_sequence(conn: &mut PgConnection) -> diesel::QueryResult<Vec<i32>> {
    diesel::RunQueryDsl::load(
        conn.with_recursive(
            "t",
            &["n"],
            RecursiveParts::new(
                sql::<Integer>("SELECT 1"),
                sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
                sql::<Integer>("SELECT n FROM t ORDER BY n"),
            ),
        ),
        conn,
    )
}

/// Builds and loads a recursive sequence over a synchronous SQLite connection.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
pub fn sqlite_sequence(conn: &mut SqliteConnection) -> diesel::QueryResult<Vec<i32>> {
    diesel::RunQueryDsl::load(
        conn.with_recursive(
            "t",
            &["n"],
            RecursiveParts::new(
                sql::<Integer>("SELECT 1"),
                sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
                sql::<Integer>("SELECT n FROM t ORDER BY n"),
            ),
        ),
        conn,
    )
}

/// Builds and loads a recursive sequence over an async PostgreSQL connection.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
#[cfg(feature = "async")]
pub async fn async_postgres_sequence(
    conn: &mut AsyncPgConnection,
) -> diesel::QueryResult<Vec<i32>> {
    diesel_async::RunQueryDsl::load(
        conn.with_recursive(
            "t",
            &["n"],
            RecursiveParts::new(
                sql::<Integer>("SELECT 1"),
                sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
                sql::<Integer>("SELECT n FROM t ORDER BY n"),
            ),
        ),
        conn,
    )
    .await
}

/// Builds and loads a recursive sequence over Diesel's async SQLite wrapper.
///
/// # Errors
///
/// Returns Diesel's query error when the CTE cannot be loaded.
#[cfg(feature = "async")]
pub async fn async_sqlite_sequence(
    conn: &mut SyncConnectionWrapper<SqliteConnection>,
) -> diesel::QueryResult<Vec<i32>> {
    diesel_async::RunQueryDsl::load(
        conn.with_recursive(
            "t",
            &["n"],
            RecursiveParts::new(
                sql::<Integer>("SELECT 1"),
                sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
                sql::<Integer>("SELECT n FROM t ORDER BY n"),
            ),
        ),
        conn,
    )
    .await
}

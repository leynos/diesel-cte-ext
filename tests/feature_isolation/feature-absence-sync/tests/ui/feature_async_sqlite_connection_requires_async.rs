//! Without `async`, a recursive CTE call on the async SQLite wrapper must not
//! compile.

use diesel::{dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_async::sync_connection_wrapper::SyncConnectionWrapper;
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Attempts a recursive CTE call on the async SQLite wrapper, which must
/// fail because `async` is not selected.
fn call_recursive_cte(conn: &SyncConnectionWrapper<SqliteConnection>) {
    let _query = conn.with_recursive(
        "series",
        &["n"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT n + 1 FROM series WHERE n < 10"),
            sql::<Integer>("SELECT n FROM series ORDER BY n"),
        ),
    );
}

/// Runs the compile-fail fixture.
fn main() {}

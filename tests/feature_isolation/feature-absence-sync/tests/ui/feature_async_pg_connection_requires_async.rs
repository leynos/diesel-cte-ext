//! Without `async`, a recursive CTE call on `AsyncPgConnection` must not
//! compile.

use diesel::{dsl::sql, sql_types::Integer};
use diesel_async::AsyncPgConnection;
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Attempts a recursive CTE call on `AsyncPgConnection`, which must fail
/// because `async` is not selected.
fn call_recursive_cte(conn: &AsyncPgConnection) {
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

//! With only `sqlite` selected, a recursive CTE call on `PgConnection` must
//! not compile.

use diesel::{dsl::sql, pg::PgConnection, sql_types::Integer};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Attempts a recursive CTE call on `PgConnection`, which must fail
/// because only `sqlite` is selected.
fn call_recursive_cte(conn: &PgConnection) {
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

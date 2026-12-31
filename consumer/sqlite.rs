//! Fresh-consumer canary: run a recursive CTE against an in-memory database.
//!
//! It covers the default and `sqlite` feature sets: the query is run on `SQLite`
//! and its rows are checked.
//!
//! The `fresh-consumer` check builds this program in a new workspace, against the
//! packaged crate, at the declared `rust-version` and with freshly resolved
//! dependencies, so it may use only the public API. It needs no network,
//! credential or fixture, and fails by not compiling or by a failed assertion.

use diesel::{Connection, RunQueryDsl, dsl::sql, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

fn sequence(conn: &mut SqliteConnection) -> diesel::QueryResult<Vec<i32>> {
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

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut conn = SqliteConnection::establish(":memory:")?;
    assert_eq!(
        sequence(&mut conn)?,
        [1, 2, 3, 4, 5],
        "the recursive CTE must return 1 to 5 in order"
    );
    Ok(())
}

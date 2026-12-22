//! A PostgreSQL recursive query cannot load through a SQLite connection.

use diesel::{RunQueryDsl, dsl::sql, pg::PgConnection, sql_types::Integer, sqlite::SqliteConnection};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Requires the compiler to reject loading a PostgreSQL query through SQLite.
fn load_on_wrong_backend(pg: &PgConnection, sqlite: &mut SqliteConnection) {
    let query = pg.with_recursive(
        "t",
        &["n"],
        RecursiveParts::new(
            sql::<Integer>("SELECT 1"),
            sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
            sql::<Integer>("SELECT n FROM t ORDER BY n"),
        ),
    );
    let _ = query.load::<i32>(sqlite);
}

/// Leaves execution empty so the fixture tests only the incompatible load.
fn main() {}

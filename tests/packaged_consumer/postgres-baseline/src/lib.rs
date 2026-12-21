//! Fresh synchronous `PostgreSQL` consumer used to qualify the packaged archive.
//!
//! The fixture selects only the `postgres` backend and requires Diesel 2.4. It
//! distinguishes a backend-specific resolver problem from a shared constraint
//! and proves the packaged query builder satisfies Diesel 2.4's query traits.

use diesel::{RunQueryDsl, dsl::sql, pg::PgConnection, sql_types::Integer};
use diesel_cte_ext::{RecursiveCTEExt, RecursiveParts};

/// Loads the ordered sequence `[1, 2, 3, 4, 5]` through a recursive CTE.
///
/// # Errors
///
/// Returns a Diesel error when the query fails to execute.
pub fn recursive_sequence(conn: &mut PgConnection) -> diesel::QueryResult<Vec<i32>> {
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

#[cfg(test)]
mod tests {
    //! Compile-time proof that the public builder satisfies Diesel's query traits.
    use super::*;
    use diesel::pg::Pg;

    #[test]
    fn builds_postgres_recursive_cte_sql() {
        let query = diesel_cte_ext::with_recursive_not_all::<Pg, (), _, _, _, _>(
            "t",
            &["n"],
            RecursiveParts::new(
                sql::<Integer>("SELECT 1"),
                sql::<Integer>("SELECT n + 1 FROM t WHERE n < 5"),
                sql::<Integer>("SELECT n FROM t ORDER BY n"),
            ),
        );
        let rendered = diesel::debug_query::<Pg, _>(&query).to_string();
        assert!(
            rendered.contains("WITH RECURSIVE"),
            "unexpected SQL: {rendered}"
        );
    }
}

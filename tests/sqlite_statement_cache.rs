#![cfg(feature = "sqlite")]
//! Regression tests for Diesel's prepared-statement cache.
//!
//! Diesel caches prepared statements by the query's Rust type when that type
//! reports a static query identifier. The table-backed query below is the real
//! cache regression: it shares a Rust type across runtime column lists but must
//! not report a static identifier. The raw-SQL cases use `sql::<Integer>`
//! fragments, which Diesel intentionally marks as unsafe to cache; they only
//! assert that the builder renders different SQL and should not be read as cache
//! regression tests.

use diesel::{
    Connection, QueryDsl, RunQueryDsl, connection::SimpleConnection, dsl::sql, sql_types::Integer,
    sqlite::SqliteConnection,
};
use diesel_cte_ext::{CteParts, RecursiveCTEExt, RecursiveParts};
use rstest::{fixture, rstest};
use std::error::Error;

#[path = "statement_cache_support/projection.rs"]
mod projection;

#[path = "statement_cache_support/sqlite_properties.rs"]
mod properties;

#[path = "statement_cache_support/recorder.rs"]
mod recorder;

use recorder::CacheRecorder;

type TestResult<T> = Result<T, Box<dyn Error>>;

fn ensure_equal<T>(context: &'static str, actual: &T, expected: &T) -> TestResult<()>
where
    T: PartialEq + std::fmt::Debug,
{
    if actual == expected {
        Ok(())
    } else {
        Err(format!("{context}: expected {expected:?}, got {actual:?}").into())
    }
}

mod schema {
    //! Table definitions used by the typed-fragment cache regression tests.

    diesel::table! {
        people (id) {
            id -> Integer,
            age -> Integer,
        }
    }

    // Describes the CTE so its body can be written with Diesel's typed DSL.
    diesel::table! {
        pairs (a) {
            a -> Integer,
            b -> Integer,
        }
    }
}

use schema::{pairs, people};

/// A CTE built from literal SQL fragments.
#[derive(Debug, Clone, Copy)]
struct CteSpec {
    name: &'static str,
    columns: &'static [&'static str],
    cte: &'static str,
    body: &'static str,
}

type CteCase = (CteSpec, CteSpec, Vec<i32>, Vec<i32>);

fn cte_fragment_text_case() -> CteCase {
    let first = CteSpec {
        name: "seed",
        columns: &["n"],
        cte: "SELECT 1",
        body: "SELECT n FROM seed",
    };
    let second = CteSpec {
        cte: "SELECT 2",
        ..first
    };
    (first, second, vec![1], vec![2])
}

fn cte_name_and_column_case() -> CteCase {
    let first = CteSpec {
        name: "a",
        columns: &["x"],
        cte: "SELECT 1",
        body: "SELECT x * 10 FROM a",
    };
    let second = CteSpec {
        name: "b",
        columns: &["y"],
        cte: "SELECT 2",
        body: "SELECT y * 100 FROM b",
    };
    (first, second, vec![10], vec![200])
}

fn load_cte(conn: &mut SqliteConnection, spec: &CteSpec) -> TestResult<Vec<i32>> {
    // Raw SQL fragments are intentionally not prepared-statement-cacheable, so
    // they are only used here to check SQL rendering rather than cache reuse.
    let rows = conn
        .with_cte(
            spec.name,
            spec.columns,
            CteParts::new(sql::<Integer>(spec.cte), sql::<Integer>(spec.body)),
        )
        .load(conn)?;
    Ok(rows)
}

fn assert_distinct_cte_rows(
    first: CteSpec,
    second: CteSpec,
    expected_first: &[i32],
    expected_second: &[i32],
) -> TestResult<()> {
    let mut conn = SqliteConnection::establish(":memory:")?;
    ensure_equal(
        "first CTE",
        &load_cte(&mut conn, &first)?,
        &expected_first.to_vec(),
    )?;
    ensure_equal(
        "second CTE",
        &load_cte(&mut conn, &second)?,
        &expected_second.to_vec(),
    )
}

fn load_recursive(conn: &mut SqliteConnection, limit: u8) -> TestResult<Vec<i32>> {
    // Raw SQL fragments are intentionally not prepared-statement-cacheable, so
    // this is only used here to check SQL rendering rather than cache reuse.
    let step = format!("SELECT n + 1 FROM nums WHERE n < {limit}");
    let rows = conn
        .with_recursive(
            "nums",
            &["n"],
            RecursiveParts::new(
                sql::<Integer>("SELECT 1"),
                sql::<Integer>(&step),
                sql::<Integer>("SELECT n FROM nums ORDER BY n"),
            ),
        )
        .load(conn)?;
    Ok(rows)
}

/// Typed fragments are safe to cache and carry static query IDs, so only the
/// CTE's runtime column list distinguishes queries built by this helper.
fn load_pairs(
    conn: &mut SqliteConnection,
    columns: &'static [&'static str],
) -> TestResult<Vec<(i32, i32)>> {
    let rows = conn
        .with_cte(
            "pairs",
            columns,
            CteParts::new(
                people::table.select((people::id, people::age)),
                pairs::table.select((pairs::a, pairs::b)),
            ),
        )
        .load(conn)?;
    Ok(rows)
}

#[fixture]
fn people_connection() -> TestResult<SqliteConnection> {
    let mut conn = SqliteConnection::establish(":memory:")?;
    conn.batch_execute(
        "CREATE TABLE people (id INTEGER PRIMARY KEY, age INTEGER NOT NULL);
         INSERT INTO people (id, age) VALUES (1, 30);",
    )?;
    Ok(conn)
}

#[rstest]
fn typed_with_cte_query_reuses_cached_statement(
    people_connection: TestResult<SqliteConnection>,
) -> TestResult<()> {
    let mut conn = people_connection?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());

    ensure_equal(
        "first execution",
        &load_pairs(&mut conn, &["a", "b"])?,
        &vec![(1, 30)],
    )?;
    ensure_equal(
        "second execution",
        &load_pairs(&mut conn, &["a", "b"])?,
        &vec![(1, 30)],
    )?;
    ensure_equal(
        "cache insertions for two executions of one query",
        &recorder.cached_sql().len(),
        &1,
    )?;
    ensure_equal("query starts", &recorder.started_count(), &2)
}

#[rstest]
fn typed_with_cte_queries_honour_their_runtime_column_lists(
    people_connection: TestResult<SqliteConnection>,
) -> TestResult<()> {
    let mut conn = people_connection?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());

    // `pairs (a, b)` binds id -> a, age -> b; `pairs (b, a)` binds id -> b, age -> a.
    // The A, B, A sequence proves each runtime column list returns its own
    // projection and that A reuses its cached statement on the third execution.
    ensure_equal(
        "pairs (a, b)",
        &load_pairs(&mut conn, &["a", "b"])?,
        &vec![(1, 30)],
    )?;
    // Before the fix this returned (1, 30): the statement cached for `pairs (a, b)`.
    ensure_equal(
        "pairs (b, a)",
        &load_pairs(&mut conn, &["b", "a"])?,
        &vec![(30, 1)],
    )?;
    ensure_equal(
        "pairs (a, b) again",
        &load_pairs(&mut conn, &["a", "b"])?,
        &vec![(1, 30)],
    )?;
    ensure_equal(
        "cache insertions for two runtime projections",
        &recorder.cached_sql().len(),
        &2,
    )?;
    ensure_equal("projection query starts", &recorder.started_count(), &3)
}

#[test]
fn uncacheable_with_cte_fragments_bypass_cache_on_sqlite() -> TestResult<()> {
    let mut conn = SqliteConnection::establish(":memory:")?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());
    let spec = CteSpec {
        name: "seed",
        columns: &["n"],
        cte: "SELECT 1",
        body: "SELECT n FROM seed",
    };
    ensure_equal("raw CTE row", &load_cte(&mut conn, &spec)?, &vec![1])?;
    ensure_equal("raw CTE row repeat", &load_cte(&mut conn, &spec)?, &vec![1])?;
    ensure_equal(
        "raw recursive rows",
        &load_recursive(&mut conn, 2)?,
        &vec![1, 2],
    )?;
    ensure_equal(
        "cache insertions for raw-SQL fragments",
        &recorder.cached_sql().len(),
        &0,
    )
}

#[rstest]
#[case::different_fragment_text(cte_fragment_text_case())]
#[case::different_names_and_columns(cte_name_and_column_case())]
fn with_cte_queries_render_their_own_sql(#[case] case: CteCase) -> TestResult<()> {
    let (first, second, expected_first, expected_second) = case;
    assert_distinct_cte_rows(first, second, &expected_first, &expected_second)
}

#[test]
fn with_recursive_queries_with_different_fragment_text_render_their_own_sql() -> TestResult<()> {
    let mut conn = SqliteConnection::establish(":memory:")?;
    ensure_equal("count to 2", &load_recursive(&mut conn, 2)?, &vec![1, 2])?;
    ensure_equal(
        "count to 4",
        &load_recursive(&mut conn, 4)?,
        &vec![1, 2, 3, 4],
    )
}

#[cfg(feature = "async")]
mod async_sqlite {
    //! Async cache-reuse tests through `SyncConnectionWrapper`.

    use super::*;
    use diesel_async::{
        AsyncConnection, RunQueryDsl as AsyncRunQueryDsl, SimpleAsyncConnection,
        sync_connection_wrapper::SyncConnectionWrapper,
    };

    async fn load_pairs_async(
        conn: &mut SyncConnectionWrapper<SqliteConnection>,
        columns: &'static [&'static str],
    ) -> diesel::QueryResult<Vec<(i32, i32)>> {
        AsyncRunQueryDsl::load(
            conn.with_cte(
                "pairs",
                columns,
                CteParts::new(
                    people::table.select((people::id, people::age)),
                    pairs::table.select((pairs::a, pairs::b)),
                ),
            ),
            conn,
        )
        .await
    }

    #[test]
    fn async_typed_with_cte_reuses_cached_statement_on_sqlite() -> TestResult<()> {
        let runtime = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()?;
        runtime.block_on(async {
            let mut conn = SyncConnectionWrapper::<SqliteConnection>::establish(":memory:").await?;
            conn.batch_execute(
                "CREATE TABLE people (id INTEGER PRIMARY KEY, age INTEGER NOT NULL);
                 INSERT INTO people (id, age) VALUES (1, 30);",
            )
            .await?;
            let recorder = CacheRecorder::new();
            conn.set_instrumentation(recorder.clone());

            // A, B, A alternates the runtime column lists and repeats A so the
            // async wrapper must both keep projections separate and reuse the
            // cached statement for the repeated list.
            let first = load_pairs_async(&mut conn, &["a", "b"]).await?;
            let second = load_pairs_async(&mut conn, &["b", "a"]).await?;
            let third = load_pairs_async(&mut conn, &["a", "b"]).await?;
            ensure_equal("async rows", &first, &vec![(1, 30)])?;
            ensure_equal("async swapped rows", &second, &vec![(30, 1)])?;
            ensure_equal("async repeated rows", &third, &vec![(1, 30)])?;
            ensure_equal("async cache insertions", &recorder.cached_sql().len(), &2)?;
            ensure_equal("async query starts", &recorder.started_count(), &3)
        })
    }
}

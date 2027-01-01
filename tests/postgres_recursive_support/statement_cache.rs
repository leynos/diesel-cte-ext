//! Prepared-statement cache regressions against embedded `PostgreSQL`.
//!
//! These tests exercise the real typed Diesel DSL through `WithCte` on one
//! connection. They verify non-static query identity, cache reuse, runtime
//! projection order, and PostgreSQL bind-type separation for identical SQL.

use diesel::connection::{Connection, SimpleConnection};
use diesel::expression::IntoSql;
use diesel::pg::Pg;
use diesel::prelude::QueryableByName;
use diesel::query_builder::QueryFragment;
use diesel::sql_types::{Integer, Text};
use diesel::{
    QueryDsl, RunQueryDsl as DieselRunQueryDsl, debug_query, dsl::sql, select, sql_query, table,
};
#[cfg(feature = "async")]
use diesel_async::{
    AsyncConnection, AsyncPgConnection, RunQueryDsl as AsyncRunQueryDsl, SimpleAsyncConnection,
};
use diesel_cte_ext::{CteParts, RecursiveCTEExt};
use pgtestkit::TemporaryDatabase;
use pgtestkit::fixtures::shared_cluster_handle;

use super::{TestResult, templated_database};

#[path = "../statement_cache_support/recorder.rs"]
mod recorder;

use recorder::CacheRecorder;

const PEOPLE_DDL: &str = "CREATE TABLE people (id INTEGER PRIMARY KEY, age INTEGER NOT NULL);
     INSERT INTO people (id, age) VALUES (1, 30);";

const CTE_OUT_SQL: &str =
    "WITH \"cte_out\" (\"v\") AS (SELECT $1) SELECT \"cte_out\".\"v\" FROM \"cte_out\"";

type ProjectedRows = Vec<(i32, i32)>;

const FORWARD_COLUMNS: &[&str] = &["a", "b"];
const SWAPPED_COLUMNS: &[&str] = &["b", "a"];

table! {
    people (id) {
        id -> Integer,
        age -> Integer,
    }
}

table! {
    pairs (a) {
        a -> Integer,
        b -> Integer,
    }
}

table! {
    #[sql_name = "cte_out"]
    int_out (v) {
        v -> Integer,
    }
}

table! {
    #[sql_name = "cte_out"]
    text_out (v) {
        v -> Text,
    }
}

#[derive(Debug, QueryableByName)]
struct PreparedParameterTypes {
    #[diesel(sql_type = Text)]
    types: String,
}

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

fn rendered_sql<Q: QueryFragment<Pg>>(query: &Q) -> String {
    let rendered = debug_query::<Pg, _>(query).to_string();
    match rendered.split_once(" -- binds: ") {
        Some((sql, _)) => sql.to_owned(),
        None => rendered,
    }
}

fn expected_projection(columns: &[&str]) -> ProjectedRows {
    if columns == FORWARD_COLUMNS {
        vec![(1, 30)]
    } else {
        vec![(30, 1)]
    }
}

fn load_pairs(
    conn: &mut diesel::pg::PgConnection,
    columns: &'static [&'static str],
) -> TestResult<ProjectedRows> {
    let rows = DieselRunQueryDsl::load(
        conn.with_cte(
            "pairs",
            columns,
            CteParts::new(
                people::table.select((people::id, people::age)),
                pairs::table.select((pairs::a, pairs::b)),
            ),
        ),
        conn,
    )?;
    Ok(rows)
}

fn seeded_connection() -> TestResult<(diesel::pg::PgConnection, TemporaryDatabase, CacheRecorder)> {
    let cluster = shared_cluster_handle()?;
    let temp_db = templated_database(cluster)?;
    let mut conn = cluster.connection().diesel_connection(temp_db.name())?;
    conn.batch_execute(PEOPLE_DDL)?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());
    Ok((conn, temp_db, recorder))
}

fn prepared_parameter_types(
    conn: &mut diesel::pg::PgConnection,
) -> TestResult<Vec<PreparedParameterTypes>> {
    let statements: Vec<PreparedParameterTypes> = DieselRunQueryDsl::load(
        sql_query(concat!(
            "SELECT parameter_types::text AS types FROM pg_prepared_statements ",
            "WHERE statement LIKE 'WITH \"cte_out\"%' ORDER BY name"
        )),
        conn,
    )?;
    Ok(statements)
}

fn assert_distinct_parameter_types(statements: &[PreparedParameterTypes]) -> TestResult<()> {
    ensure_equal(
        "prepared statements for distinct bind types",
        &statements.len(),
        &2,
    )?;
    let has_integer = statements
        .iter()
        .any(|statement| statement.types.contains("integer"));
    let has_text = statements
        .iter()
        .any(|statement| statement.types.contains("text"));
    if !has_integer || !has_text {
        let types: Vec<&str> = statements
            .iter()
            .map(|statement| statement.types.as_str())
            .collect();
        return Err(format!("expected integer and text parameters, saw {types:?}").into());
    }
    Ok(())
}

#[test]
fn typed_with_cte_projections_honour_runtime_column_lists_on_postgres() -> TestResult<()> {
    let (mut conn, _temp_db, recorder) = seeded_connection()?;
    for (index, columns) in [FORWARD_COLUMNS, SWAPPED_COLUMNS, FORWARD_COLUMNS]
        .into_iter()
        .enumerate()
    {
        let rows = load_pairs(&mut conn, columns)?;
        ensure_equal(
            "typed projection rows",
            &rows,
            &expected_projection(columns),
        )
        .map_err(|error| format!("step {index}: {error}"))?;
    }
    ensure_equal(
        "cache insertions for two runtime projections",
        &recorder.cached_sql().len(),
        &2,
    )?;
    ensure_equal("projection query starts", &recorder.started_count(), &3)
}

#[test]
fn typed_with_cte_queries_with_identical_sql_keep_distinct_bind_types() -> TestResult<()> {
    let (mut conn, _temp_db, recorder) = seeded_connection()?;

    let value = 7_i32;
    let int_query = conn.with_cte(
        "cte_out",
        &["v"],
        CteParts::new(
            select(value.into_sql::<Integer>()),
            int_out::table.select(int_out::v),
        ),
    );
    let text_value = String::from("seven");
    let text_query = conn.with_cte(
        "cte_out",
        &["v"],
        CteParts::new(
            select(text_value.into_sql::<Text>()),
            text_out::table.select(text_out::v),
        ),
    );

    ensure_equal(
        "identical rendered SQL",
        &rendered_sql(&int_query),
        &CTE_OUT_SQL.to_owned(),
    )?;
    ensure_equal(
        "identical rendered SQL",
        &rendered_sql(&text_query),
        &CTE_OUT_SQL.to_owned(),
    )?;

    let int_rows: Vec<i32> = DieselRunQueryDsl::load(int_query.clone(), &mut conn)?;
    let int_repeat: Vec<i32> = DieselRunQueryDsl::load(int_query, &mut conn)?;
    let text_rows: Vec<String> = DieselRunQueryDsl::load(text_query.clone(), &mut conn)?;
    let text_repeat: Vec<String> = DieselRunQueryDsl::load(text_query, &mut conn)?;

    ensure_equal("integer bind rows", &int_rows, &vec![7])?;
    ensure_equal("integer bind repeat", &int_repeat, &vec![7])?;
    ensure_equal("text bind rows", &text_rows, &vec![String::from("seven")])?;
    ensure_equal(
        "text bind repeat",
        &text_repeat,
        &vec![String::from("seven")],
    )?;
    ensure_equal(
        "cache insertions for two SQL-identical bind-type queries",
        &recorder.cached_sql().len(),
        &2,
    )?;

    let statements = prepared_parameter_types(&mut conn)?;
    assert_distinct_parameter_types(&statements)
}

#[test]
fn uncacheable_with_cte_fragments_bypass_cache_on_postgres() -> TestResult<()> {
    let (mut conn, _temp_db, recorder) = seeded_connection()?;

    let load = |connection: &mut diesel::pg::PgConnection| -> TestResult<i32> {
        let value: i32 = DieselRunQueryDsl::get_result(
            connection.with_cte(
                "seed",
                &["value"],
                CteParts::new(
                    sql::<Integer>("SELECT 42"),
                    sql::<Integer>("SELECT value FROM seed"),
                ),
            ),
            connection,
        )?;
        Ok(value)
    };
    ensure_equal("raw CTE value", &load(&mut conn)?, &42)?;
    ensure_equal("raw CTE value repeat", &load(&mut conn)?, &42)?;
    ensure_equal(
        "cache insertions for raw-SQL fragments",
        &recorder.cached_sql().len(),
        &0,
    )
}

#[cfg(feature = "async")]
fn runtime() -> TestResult<tokio::runtime::Runtime> {
    Ok(tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?)
}

#[cfg(feature = "async")]
fn async_database() -> TestResult<TemporaryDatabase> {
    let cluster = shared_cluster_handle()?;
    Ok(templated_database(cluster)?)
}

#[cfg(feature = "async")]
async fn async_seeded_connection(db_url: &str) -> TestResult<(AsyncPgConnection, CacheRecorder)> {
    let mut conn = AsyncPgConnection::establish(db_url).await?;
    conn.batch_execute(PEOPLE_DDL).await?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());
    Ok((conn, recorder))
}

#[cfg(feature = "async")]
async fn load_pairs_async(
    conn: &mut AsyncPgConnection,
    columns: &'static [&'static str],
) -> diesel::QueryResult<ProjectedRows> {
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

#[cfg(feature = "async")]
#[test]
fn async_typed_with_cte_reuses_cached_statement_on_postgres() -> TestResult<()> {
    let temp_db = async_database()?;
    let db_url = temp_db.url().to_owned();
    let rt = runtime()?;
    rt.block_on(async {
        let (mut conn, recorder) = async_seeded_connection(&db_url).await?;
        let first = load_pairs_async(&mut conn, FORWARD_COLUMNS).await?;
        let second = load_pairs_async(&mut conn, FORWARD_COLUMNS).await?;
        ensure_equal("async rows", &first, &vec![(1, 30)])?;
        ensure_equal("async repeat rows", &second, &vec![(1, 30)])?;
        ensure_equal("async cache insertions", &recorder.cached_sql().len(), &1)?;
        ensure_equal("async query starts", &recorder.started_count(), &2)
    })
}

#[cfg(feature = "async")]
#[test]
fn async_identical_sql_keeps_distinct_bind_types_on_postgres() -> TestResult<()> {
    let temp_db = async_database()?;
    let db_url = temp_db.url().to_owned();
    let rt = runtime()?;
    rt.block_on(async {
        let (mut conn, recorder) = async_seeded_connection(&db_url).await?;
        let value = 7_i32;
        let int_query = conn.with_cte(
            "cte_out",
            &["v"],
            CteParts::new(
                select(value.into_sql::<Integer>()),
                int_out::table.select(int_out::v),
            ),
        );
        let text_value = String::from("seven");
        let text_query = conn.with_cte(
            "cte_out",
            &["v"],
            CteParts::new(
                select(text_value.into_sql::<Text>()),
                text_out::table.select(text_out::v),
            ),
        );
        ensure_equal(
            "async identical rendered SQL",
            &rendered_sql(&int_query),
            &CTE_OUT_SQL.to_owned(),
        )?;
        ensure_equal(
            "async identical rendered SQL",
            &rendered_sql(&text_query),
            &CTE_OUT_SQL.to_owned(),
        )?;
        let int_rows: Vec<i32> = AsyncRunQueryDsl::load(int_query.clone(), &mut conn).await?;
        let int_repeat: Vec<i32> = AsyncRunQueryDsl::load(int_query, &mut conn).await?;
        let text_rows: Vec<String> = AsyncRunQueryDsl::load(text_query.clone(), &mut conn).await?;
        let text_repeat: Vec<String> = AsyncRunQueryDsl::load(text_query, &mut conn).await?;
        ensure_equal("async integer rows", &int_rows, &vec![7])?;
        ensure_equal("async integer repeat", &int_repeat, &vec![7])?;
        ensure_equal("async text rows", &text_rows, &vec![String::from("seven")])?;
        ensure_equal(
            "async text repeat",
            &text_repeat,
            &vec![String::from("seven")],
        )?;
        ensure_equal(
            "async cache insertions for distinct bind types",
            &recorder.cached_sql().len(),
            &2,
        )?;
        let statements: Vec<PreparedParameterTypes> = AsyncRunQueryDsl::load(
            sql_query(concat!(
                "SELECT parameter_types::text AS types FROM pg_prepared_statements ",
                "WHERE statement LIKE 'WITH \"cte_out\"%' ORDER BY name"
            )),
            &mut conn,
        )
        .await?;
        assert_distinct_parameter_types(&statements)?;
        Ok::<_, Box<dyn std::error::Error + Send + Sync>>(())
    })
}

//! Async prepared-statement cache regressions against embedded `PostgreSQL`.
//!
//! Child module of `statement_cache` exercising `AsyncPgConnection` cache
//! reuse, runtime column lists, and identical-SQL bind-type separation.

use super::*;

use rstest::{fixture, rstest};

#[fixture]
fn seeded_async_connection() -> TestResult<(tokio::runtime::Runtime, TemporaryDatabase, String)> {
    let cluster = crate::shared_cluster()?;
    let temp_db = templated_database(cluster)?;
    let db_url = temp_db.url().to_owned();
    let rt = tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?;
    Ok((rt, temp_db, db_url))
}

async fn async_seeded_connection(db_url: &str) -> TestResult<(AsyncPgConnection, CacheRecorder)> {
    let mut conn = AsyncPgConnection::establish(db_url).await?;
    conn.batch_execute(PEOPLE_DDL).await?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());
    Ok((conn, recorder))
}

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

#[rstest]
fn async_typed_with_cte_reuses_cached_statement_on_postgres(
    seeded_async_connection: TestResult<(tokio::runtime::Runtime, TemporaryDatabase, String)>,
) -> TestResult<()> {
    let (rt, _temp_db, db_url) = seeded_async_connection?;
    rt.block_on(async {
        let (mut conn, recorder) = async_seeded_connection(&db_url).await?;
        // A, B, A alternates the runtime column lists and repeats A so the
        // async connection must keep projections separate and reuse the cached
        // statement for the repeated list.
        let mut rows = Vec::new();
        for columns in [FORWARD_COLUMNS, SWAPPED_COLUMNS, FORWARD_COLUMNS] {
            let actual = load_pairs_async(&mut conn, columns).await?;
            ensure_equal(
                "async projection rows",
                &actual,
                &expected_projection(columns),
            )?;
            rows.push(actual);
        }
        ensure_equal(
            "async distinct projections",
            &rows,
            &vec![vec![(1, 30)], vec![(30, 1)], vec![(1, 30)]],
        )?;
        ensure_equal("async cache insertions", &recorder.cached_sql().len(), &2)?;
        ensure_equal("async query starts", &recorder.started_count(), &3)
    })
}

#[rstest]
fn async_identical_sql_keeps_distinct_bind_types_on_postgres(
    seeded_async_connection: TestResult<(tokio::runtime::Runtime, TemporaryDatabase, String)>,
) -> TestResult<()> {
    let (rt, _temp_db, db_url) = seeded_async_connection?;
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

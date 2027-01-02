//! Bounded property checks for typed CTE sequences on one SQLite connection.
//!
//! Each generated case runs a sequence of typed `WithCte` queries with
//! alternating runtime column lists on one connection. Every step is checked
//! against its explicit expected projection and against a fresh connection to
//! the same shared in-memory database, and the primary connection's cache
//! insertions are counted to prove repeated column lists reuse their cached
//! statement.

use std::collections::BTreeSet;
use std::sync::atomic::{AtomicUsize, Ordering};

use diesel::Connection;
use diesel::connection::SimpleConnection;
use diesel::sqlite::SqliteConnection;
use proptest::prelude::*;
use proptest::test_runner::{Config, RngSeed};

use super::projection::{ProjectionChoice, expected_projection, projection_steps};
use super::recorder::CacheRecorder;
use super::{TestResult, ensure_equal, load_pairs};

const PEOPLE_DDL: &str = "CREATE TABLE people (id INTEGER PRIMARY KEY, age INTEGER NOT NULL);
     INSERT INTO people (id, age) VALUES (1, 30);";

static NEXT_DATABASE: AtomicUsize = AtomicUsize::new(0);

fn shared_database_uri() -> String {
    let id = NEXT_DATABASE.fetch_add(1, Ordering::Relaxed);
    format!("file:cte_statement_cache_{id}?mode=memory&cache=shared")
}

fn property_config() -> Config {
    Config {
        cases: 24,
        rng_seed: RngSeed::Fixed(0x905),
        failure_persistence: None,
        ..Config::default()
    }
}

fn seeded_connection(uri: &str) -> TestResult<(SqliteConnection, CacheRecorder)> {
    let mut conn = SqliteConnection::establish(uri)?;
    conn.batch_execute(PEOPLE_DDL)?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());
    Ok((conn, recorder))
}

fn fresh_oracle_rows(uri: &str, columns: &'static [&'static str]) -> TestResult<Vec<(i32, i32)>> {
    let mut conn = SqliteConnection::establish(uri)?;
    load_pairs(&mut conn, columns)
}

fn verify_sequence(steps: &[ProjectionChoice]) -> TestResult<()> {
    let uri = shared_database_uri();
    let (mut conn, recorder) = seeded_connection(&uri)?;
    let total_steps = steps.len();
    for (index, choice) in steps.iter().copied().enumerate() {
        let columns = choice.columns();
        let actual = load_pairs(&mut conn, columns)
            .map_err(|error| format!("shared connection step {index}: {error}"))?;
        ensure_equal(
            "explicit projection",
            &actual,
            &expected_projection(columns),
        )
        .map_err(|error| format!("step {index} ({columns:?}): {error}"))?;
        let fresh = fresh_oracle_rows(&uri, columns)
            .map_err(|error| format!("fresh connection step {index}: {error}"))?;
        ensure_equal("fresh connection oracle", &fresh, &actual)
            .map_err(|error| format!("step {index} ({columns:?}): {error}"))?;
    }
    let distinct_keys = steps
        .iter()
        .map(|choice| choice.columns())
        .collect::<BTreeSet<_>>()
        .len();
    ensure_equal(
        "cache insertions for distinct projection SQL",
        &recorder.cached_sql().len(),
        &distinct_keys,
    )?;
    ensure_equal("query starts", &recorder.started_count(), &total_steps)
}

proptest! {
    #![proptest_config(property_config())]

    /// Generated sequences of typed CTE projections with alternating runtime
    /// column lists must return each query's own projection on one connection.
    #[test]
    fn generated_typed_cte_sequences_keep_per_projection_rows(
        steps in projection_steps(8),
    ) {
        verify_sequence(&steps)
            .map_err(|error| TestCaseError::fail(error.to_string()))?;
    }
}

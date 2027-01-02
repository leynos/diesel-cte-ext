//! Bounded, reproducible property tests for typed CTE projection sequences.
//!
//! Runs generated sequences of typed `WithCte` queries with alternating
//! runtime column lists on one embedded PostgreSQL connection. Each step is
//! checked against the explicit expected projection and against a fresh
//! connection to the same seeded database, and the cache insertion count is
//! compared with the number of distinct runtime column lists in the sequence.

use std::collections::BTreeSet;

use diesel::connection::{Connection, SimpleConnection};
use pgtestkit::{ClusterHandle, TemporaryDatabase};
use proptest::prelude::*;
use proptest::test_runner::{Config, RngSeed, TestRunner};

use super::projection::{ProjectionCase, ProjectionChoice, expected_projection, projection_steps};
use super::recorder::CacheRecorder;
use super::{PEOPLE_DDL, TestResult, load_pairs, templated_database};

fn property_config() -> Config {
    Config {
        cases: 16,
        rng_seed: RngSeed::Fixed(0x905),
        failure_persistence: None,
        ..Config::default()
    }
}

fn seeded_database(cluster: &ClusterHandle) -> TestResult<TemporaryDatabase> {
    let temp_db = templated_database(cluster)?;
    let mut conn = cluster.connection().diesel_connection(temp_db.name())?;
    conn.batch_execute(PEOPLE_DDL)?;
    Ok(temp_db)
}

fn instrumented_connection(
    cluster: &ClusterHandle,
    database: &str,
) -> TestResult<(diesel::pg::PgConnection, CacheRecorder)> {
    let mut conn = cluster.connection().diesel_connection(database)?;
    let recorder = CacheRecorder::new();
    conn.set_instrumentation(recorder.clone());
    Ok((conn, recorder))
}

fn oracle_rows(
    cluster: &ClusterHandle,
    database: &str,
    columns: ProjectionCase,
) -> TestResult<Vec<(i32, i32)>> {
    let mut conn = cluster.connection().diesel_connection(database)?;
    load_pairs(&mut conn, columns)
}

fn verify_sequence(
    cluster: &ClusterHandle,
    database: &str,
    steps: &[ProjectionChoice],
) -> TestResult<()> {
    let (mut conn, recorder) = instrumented_connection(cluster, database)?;
    let total_steps = steps.len();
    for (index, choice) in steps.iter().copied().enumerate() {
        let columns = choice.columns();
        let actual = load_pairs(&mut conn, columns)
            .map_err(|error| format!("shared connection step {index}: {error}"))?;
        let expected = expected_projection(columns);
        if actual != expected {
            return Err(format!(
                "step {index} ({columns:?}) expected {expected:?}, got {actual:?}"
            )
            .into());
        }
        let fresh = oracle_rows(cluster, database, columns)
            .map_err(|error| format!("fresh connection step {index}: {error}"))?;
        if fresh != actual {
            return Err(format!(
                concat!(
                    "step {index} ({columns:?}) fresh connection returned {fresh:?}, ",
                    "shared connection returned {actual:?}"
                ),
                index = index,
                columns = columns,
                fresh = fresh,
                actual = actual,
            )
            .into());
        }
    }
    let distinct_keys = steps
        .iter()
        .map(|choice| choice.columns())
        .collect::<BTreeSet<_>>()
        .len();
    let cached = recorder.cached_sql().len();
    if cached != distinct_keys {
        return Err(format!(
            concat!(
                "expected {distinct_keys} cache insertions for distinct projection SQL, ",
                "recorded {cached}"
            ),
            distinct_keys = distinct_keys,
            cached = cached,
        )
        .into());
    }
    let started = recorder.started_count();
    if started != total_steps {
        return Err(format!("expected {total_steps} query starts, recorded {started}").into());
    }
    Ok(())
}

/// Generated sequences of typed CTE projections with alternating runtime
/// column lists must return each query's own projection on one connection.
#[test]
fn generated_typed_cte_sequences_keep_per_projection_rows() -> TestResult<()> {
    let cluster = crate::shared_cluster()?;
    let temp_db = seeded_database(cluster)?;
    let database = temp_db.name().to_owned();
    let mut runner = TestRunner::new(property_config());
    let strategy = projection_steps(6);
    runner
        .run(&strategy, |steps| {
            verify_sequence(cluster, &database, &steps)
                .map_err(|error| TestCaseError::fail(error.to_string()))?;
            Ok(())
        })
        .map_err(|error| format!("projection property failed: {error}").into())
}

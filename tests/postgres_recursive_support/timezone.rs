//! Timezone behaviour tests for Diesel connections on embedded PostgreSQL.
//!
//! Verifies that Diesel's connection setup leaves sessions in UTC even when
//! the database default is a non-UTC IANA zone. Fixed-zone regression anchors
//! stay alongside a bounded property over representative zone names.

use diesel::RunQueryDsl as DieselRunQueryDsl;
use diesel::{dsl::sql, sql_types::Text};
#[cfg(feature = "async")]
use diesel_async::{AsyncConnection, AsyncPgConnection, RunQueryDsl as AsyncRunQueryDsl};
use pgtestkit::ClusterHandle;
use pgtestkit::fixtures::shared_cluster_handle;
use proptest::{
    prelude::*,
    sample::select,
    test_runner::{Config, TestCaseError},
};

use super::{TestResult, templated_database};

/// Representative non-UTC IANA defaults sampled by the property test.
const NON_UTC_IANA_DEFAULTS: &[&str] = &[
    "America/New_York",
    "Europe/London",
    "Europe/Berlin",
    "Asia/Tokyo",
    "Asia/Kolkata",
    "Pacific/Auckland",
    "Africa/Johannesburg",
    "America/Los_Angeles",
];

/// Points a database's default session time zone at `timezone`.
///
/// This makes the Diesel connection tests discriminating: if Diesel stopped
/// running its own `SET TIME ZONE 'UTC'` while establishing a connection, the
/// session would inherit this database default and the assertion would fail.
/// The helper verifies that PostgreSQL recorded the setting before returning.
fn use_non_utc_database_default(
    cluster: &ClusterHandle,
    database_name: &str,
    timezone: &str,
) -> TestResult<()> {
    let mut admin = cluster.connection().diesel_connection("postgres")?;
    let escaped_name = database_name.replace('"', "\"\"");
    let escaped_timezone = timezone.replace('\'', "''");
    let statement =
        format!("ALTER DATABASE \"{escaped_name}\" SET timezone TO '{escaped_timezone}'");
    DieselRunQueryDsl::execute(diesel::sql_query(statement), &mut admin)?;
    let escaped_literal = database_name.replace('\'', "''");
    let check = format!(
        concat!(
            "SELECT COALESCE((SELECT setconfig::text FROM pg_db_role_setting s ",
            "JOIN pg_database d ON d.oid = s.setdatabase ",
            "WHERE d.datname = '{}' LIMIT 1), '')"
        ),
        escaped_literal
    );
    let configured: String = DieselRunQueryDsl::get_result(sql::<Text>(&check), &mut admin)?;
    let expected = format!("timezone={}", timezone.to_ascii_lowercase());
    if !configured.to_ascii_lowercase().contains(&expected) {
        return Err(
            format!("database default timezone {timezone} was not recorded: {configured}").into(),
        );
    }
    Ok(())
}

fn verify_sync_connection_uses_utc(timezone: &str) -> TestResult<()> {
    let cluster = shared_cluster_handle()?;
    let temp_db = templated_database(cluster)?;
    use_non_utc_database_default(cluster, temp_db.name(), timezone)?;
    // Diesel's `PgConnection::establish` runs `SET TIME ZONE 'UTC'` itself;
    // the database default above ensures the query would see a non-UTC zone
    // if that setup did not run.
    let mut conn = cluster.connection().diesel_connection(temp_db.name())?;
    let actual: String = DieselRunQueryDsl::get_result(sql::<Text>("SHOW TIME ZONE"), &mut conn)?;

    if actual != "UTC" {
        return Err(format!(
            "expected time zone UTC for database default {timezone} but saw {actual}"
        )
        .into());
    }
    Ok(())
}

#[cfg(feature = "async")]
fn verify_async_connection_uses_utc(timezone: &str) -> TestResult<()> {
    use tokio::runtime::Builder;

    let cluster = shared_cluster_handle()?;
    let temp_db = templated_database(cluster)?;
    use_non_utc_database_default(cluster, temp_db.name(), timezone)?;
    let db_url = temp_db.url().to_owned();
    let rt = Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .build()?;

    rt.block_on(async move {
        // `AsyncPgConnection::establish` runs `SET TIME ZONE 'UTC'` itself;
        // the database default above makes the assertion fail if it does not.
        let mut conn = AsyncPgConnection::establish(&db_url).await?;
        let actual: String =
            AsyncRunQueryDsl::get_result(sql::<Text>("SHOW TIME ZONE"), &mut conn).await?;

        if actual != "UTC" {
            return Err(format!(
                "expected time zone UTC for database default {timezone} but saw {actual}"
            )
            .into());
        }
        Ok::<_, Box<dyn std::error::Error + Send + Sync>>(())
    })?;

    Ok(())
}

#[test]
fn diesel_connection_uses_utc_timezone() -> TestResult<()> {
    verify_sync_connection_uses_utc("America/New_York")
}

#[cfg(feature = "async")]
#[test]
fn async_diesel_connection_uses_utc_timezone() -> TestResult<()> {
    verify_async_connection_uses_utc("America/New_York")
}

proptest! {
    #![proptest_config(Config {
        cases: 16,
        failure_persistence: None,
        ..Config::default()
    })]

    #[test]
    fn diesel_connections_use_utc_for_generated_non_utc_defaults(
        timezone in select(NON_UTC_IANA_DEFAULTS)
    ) {
        verify_sync_connection_uses_utc(timezone)
            .map_err(|err| TestCaseError::fail(err.to_string()))?;
        #[cfg(feature = "async")]
        verify_async_connection_uses_utc(timezone)
            .map_err(|err| TestCaseError::fail(err.to_string()))?;
    }
}

//! Compile-time proof that an unselected backend does not gain the extension.
//!
//! The crate enables only `diesel-cte-ext`'s `postgres` feature while compiling
//! Diesel's SQLite backend itself, so `RecursiveCTEExt` must not be implemented
//! for `SqliteConnection` and the UI fixture must fail.
//!
//! Run it directly with:
//! `cargo test --manifest-path tests/feature_isolation/Cargo.toml \
//! -p feature-absence-postgres --test feature_absence --locked --offline`.

#[test]
fn sqlite_gains_no_extension_when_only_postgres_is_selected() {
    let cases = trybuild::TestCases::new();
    cases.pass("tests/ui/feature_postgres_connection_has_extension.rs");
    cases.compile_fail("tests/ui/feature_sqlite_connection_requires_sqlite.rs");
}

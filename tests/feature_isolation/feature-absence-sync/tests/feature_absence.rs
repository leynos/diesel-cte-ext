//! Compile-time proof that asynchronous connections need the `async` feature.
//!
//! The crate selects both backends without `diesel-cte-ext`'s `async` feature
//! while declaring `diesel-async` directly, so the asynchronous connection
//! types resolve but must not implement `RecursiveCTEExt`.
//!
//! Run it directly with:
//! `cargo test --manifest-path tests/feature_isolation/Cargo.toml \
//! -p feature-absence-sync --test feature_absence --locked --offline`.

#[test]
fn async_connections_gain_no_extension_without_the_async_feature() {
    let cases = trybuild::TestCases::new();
    cases.pass("tests/ui/feature_sync_connections_have_extension.rs");
    cases.compile_fail("tests/ui/feature_async_pg_connection_requires_async.rs");
    cases.compile_fail("tests/ui/feature_async_sqlite_connection_requires_async.rs");
}

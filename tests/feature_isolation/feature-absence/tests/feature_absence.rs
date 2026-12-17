//! Compile-time proof that an unselected backend does not gain the extension.
//!
//! The rotation of fixtures proves the selected backend works; this case proves
//! the complement. The crate enables only `diesel-cte-ext`'s `sqlite` feature
//! while compiling Diesel's PostgreSQL backend itself, so `RecursiveCTEExt`
//! must not be implemented for `PgConnection` and the UI fixture must fail.
//!
//! Run it directly with:
//! `cargo test --manifest-path tests/feature_isolation/Cargo.toml \
//! -p feature-absence --test feature_absence --locked --offline`.

#[test]
fn an_unselected_backend_gains_no_extension() {
    let cases = trybuild::TestCases::new();
    cases.pass("tests/ui/sqlite_connection_has_extension.rs");
    cases.compile_fail("tests/ui/postgres_connection_has_no_extension.rs");
}

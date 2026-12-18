//! Dependency-graph assertions for the feature matrix.

use std::collections::BTreeSet;

use crate::tree::PackageTree;

/// A fixture whose Cargo package name may appear in diagnostics.
pub(crate) trait FixtureName {
    /// Returns the fixture's Cargo package name.
    fn name(&self) -> &'static str;
}

/// A fixture used by the combined and default graph assertions.
pub(crate) trait GraphFixture: FixtureName {
    /// Returns the fixture's extra features.
    fn features(&self) -> &[&str];

    /// Returns whether the fixture selects `async`.
    fn is_async(&self) -> bool;
}

/// The package whose backend features are being compared.
#[derive(Clone, Copy)]
pub(crate) enum FeatureOwner {
    /// The synchronous Diesel package.
    Diesel,
    /// The optional asynchronous package.
    DieselAsync,
}

impl FeatureOwner {
    /// Returns the package name used in diagnostics.
    const fn as_str(self) -> &'static str {
        match self {
            Self::Diesel => "diesel",
            Self::DieselAsync => "diesel-async",
        }
    }
}

/// Fails when a package is absent from a fixture's normal graph.
pub(crate) fn assert_package_present(
    tree: &PackageTree,
    package: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    if tree.contains_key(package) {
        return Ok(());
    }
    Err(format!("{package} is missing from the fixture's normal dependency graph").into())
}

/// Fails when a package the fixture must not pull in is present.
pub(crate) fn assert_package_absent(
    tree: &PackageTree,
    package: &str,
    fixture: &impl FixtureName,
) -> Result<(), Box<dyn std::error::Error>> {
    let Some(features) = tree.get(package) else {
        return Ok(());
    };
    Err(format!(
        "fixture {} must not select {package} in its normal graph; \
         features {features:?}",
        fixture.name()
    )
    .into())
}

/// Asserts that Diesel enables exactly the expected backend features.
pub(crate) fn assert_diesel_backends(
    fixture: &impl FixtureName,
    tree: &PackageTree,
    expected: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    let features = tree
        .get("diesel")
        .ok_or_else(|| format!("diesel is missing from the {} normal graph", fixture.name()))?;
    assert_backend_features(fixture, features, expected, FeatureOwner::Diesel)
}

/// Asserts that `diesel-async` appears exactly when `async` is selected, with
/// the expected backends and without the others.
pub(crate) fn assert_async_state(
    fixture: &impl FixtureName,
    tree: &PackageTree,
    is_async: bool,
    expected_backends: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    match (is_async, tree.get("diesel-async")) {
        (false, Some(features)) => Err(format!(
            "fixture {} is synchronous but the normal graph contains \
             diesel-async with {features:?}",
            fixture.name()
        )
        .into()),
        (false, None) => Ok(()),
        (true, None) => Err(format!(
            "fixture {} selects async but diesel-async is absent",
            fixture.name()
        )
        .into()),
        (true, Some(features)) => assert_async_features(fixture, features, expected_backends),
    }
}

/// Asserts the features enabled on `diesel-async` for an async fixture.
fn assert_async_features(
    fixture: &impl FixtureName,
    features: &BTreeSet<String>,
    expected_backends: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    assert_required_features(fixture, features, &["tokio", "async-connection-wrapper"])?;
    assert_backend_features(
        fixture,
        features,
        expected_backends,
        FeatureOwner::DieselAsync,
    )
}

/// Asserts that every named `diesel-async` feature is enabled.
fn assert_required_features(
    fixture: &impl FixtureName,
    features: &BTreeSet<String>,
    required: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    for feature in required {
        if !features.contains(*feature) {
            return Err(format!(
                "fixture {}: diesel-async is missing feature {feature}; \
                 features {features:?}",
                fixture.name()
            )
            .into());
        }
    }
    Ok(())
}

/// Asserts that exactly the expected backend features are enabled on `owner`.
fn assert_backend_features(
    fixture: &impl FixtureName,
    features: &BTreeSet<String>,
    expected: &[&str],
    owner: FeatureOwner,
) -> Result<(), Box<dyn std::error::Error>> {
    for backend in ["postgres", "sqlite"] {
        let is_expected = expected.contains(&backend);
        let is_present = features.contains(backend);
        if is_present != is_expected {
            return Err(format!(
                "fixture {}: {} backend {backend} is {is_present}, expected \
                 {is_expected}; features {features:?}",
                fixture.name(),
                owner.as_str()
            )
            .into());
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    //! Negative controls for the graph assertions.
    //!
    //! The matrix stops at its first failure, so its PostgreSQL case masks the
    //! synchronous leak. These tests exercise the same assertion directly with
    //! the old manifest's synchronous graph, proving it rejects `diesel-async`
    //! rather than passing vacuously.

    use super::*;

    /// A fixture name for the synthetic cases.
    struct Probe;

    impl FixtureName for Probe {
        fn name(&self) -> &'static str {
            "sqlite-sync"
        }
    }

    /// Builds a package tree from `(package, features)` pairs.
    fn tree(entries: &[(&str, &[&str])]) -> PackageTree {
        entries
            .iter()
            .map(|(package, features)| {
                (
                    (*package).to_owned(),
                    features
                        .iter()
                        .map(|feature| (*feature).to_owned())
                        .collect(),
                )
            })
            .collect()
    }

    /// The old manifest's synchronous graph: `diesel-async` arrives with the
    /// wrapper and Tokio features even though the fixture selects no `async`.
    fn leaked_sync_tree() -> PackageTree {
        tree(&[
            ("diesel-cte-ext", &[]),
            ("diesel", &["sqlite"]),
            (
                "diesel-async",
                &[
                    "async-connection-wrapper",
                    "postgres",
                    "sqlite",
                    "sync-connection-wrapper",
                    "tokio",
                    "tokio-postgres",
                ],
            ),
        ])
    }

    #[test]
    fn synchronous_graph_is_rejected_when_it_contains_diesel_async() {
        let error = assert_async_state(&Probe, &leaked_sync_tree(), false, &["sqlite"])
            .expect_err("a synchronous graph containing diesel-async must fail");
        let message = error.to_string();
        assert!(
            message.contains("sqlite-sync is synchronous") && message.contains("diesel-async"),
            "unexpected error: {message}"
        );
    }

    #[test]
    fn synchronous_graph_without_diesel_async_is_accepted() {
        let clean = tree(&[("diesel-cte-ext", &[]), ("diesel", &["sqlite"])]);
        assert_async_state(&Probe, &clean, false, &["sqlite"])
            .expect("a synchronous graph without diesel-async must pass");
    }

    #[test]
    fn async_graph_missing_diesel_async_is_rejected() {
        let clean = tree(&[("diesel-cte-ext", &[]), ("diesel", &["postgres"])]);
        let error = assert_async_state(&Probe, &clean, true, &["postgres"])
            .expect_err("an async fixture without diesel-async must fail");
        assert!(
            error.to_string().contains("diesel-async is absent"),
            "unexpected error: {error}"
        );
    }

    #[test]
    fn async_graph_with_the_wrong_backend_is_rejected() {
        let wrong = tree(&[
            ("diesel-cte-ext", &[]),
            ("diesel", &["postgres"]),
            (
                "diesel-async",
                &["async-connection-wrapper", "postgres", "tokio"],
            ),
        ]);
        let error = assert_async_state(&Probe, &wrong, true, &["sqlite"])
            .expect_err("an async fixture with the wrong backend must fail");
        assert!(
            error
                .to_string()
                .contains("backend postgres is true, expected false"),
            "unexpected error: {error}"
        );
    }
}

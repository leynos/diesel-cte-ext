//! The feature-matrix implementation, compiled only for the harness test
//! target.

use std::{
    collections::BTreeSet,
    env,
    path::{Path, PathBuf},
};

use crate::{
    cargo::{CargoRunner, EnvReader},
    tree::{PackageTree, parse_package_tree},
};

/// One fixture and the single-backend feature selection it proves.
struct Case {
    /// Cargo package name of the fixture.
    package: &'static str,
    /// Backend feature the fixture selects.
    backend: &'static str,
    /// Whether the fixture also selects `async`.
    is_async: bool,
}

/// The four single-backend combinations.
const CASES: [Case; 4] = [
    Case {
        package: "postgres-sync",
        backend: "postgres",
        is_async: false,
    },
    Case {
        package: "postgres-async",
        backend: "postgres",
        is_async: true,
    },
    Case {
        package: "sqlite-sync",
        backend: "sqlite",
        is_async: false,
    },
    Case {
        package: "sqlite-async",
        backend: "sqlite",
        is_async: true,
    },
];

/// A fixture used to prove a combined default-backend graph.
struct CombinedCase {
    /// Cargo package name of the fixture.
    package: &'static str,
    /// Extra fixture features that select the second backend.
    features: &'static [&'static str],
    /// Whether the fixture also selects `async`.
    is_async: bool,
}

/// The combined default-backend graph cases.
const COMBINED_CASES: [CombinedCase; 2] = [
    CombinedCase {
        package: "postgres-sync",
        features: &["both"],
        is_async: false,
    },
    CombinedCase {
        package: "postgres-async",
        features: &["both"],
        is_async: true,
    },
];

/// Root-library feature sets that must compile without a fixture.
const ROOT_LIBRARY_CASES: [&[&str]; 2] = [
    &["--no-default-features"],
    &["--no-default-features", "--features", "async"],
];

/// Checks every fixture and root-library contract.
///
/// Compile and graph checks run per case so a leak fails fast; runtime tests
/// follow, keeping graph failures reportable even when the embedded PostgreSQL
/// runtime is unavailable.
#[test]
#[ignore = "run via make test-feature-isolation"]
fn backend_and_async_features_are_independently_selectable()
-> Result<(), Box<dyn std::error::Error>> {
    let workspace = Path::new(env!("CARGO_MANIFEST_DIR")).join("..");
    let fixture_manifest = workspace.join("Cargo.toml");
    let root_manifest = workspace.join("../../Cargo.toml");
    let read_env = |name: &str| env::var_os(name);
    let env_reader: &EnvReader<'_> = &read_env;
    let runner = CargoRunner::new(feature_target_dir(&workspace), env_reader);

    for case in &CASES {
        check_fixture_compiles(&runner, &fixture_manifest, case.package, &[])?;
        assert_single_backend_graph(&runner, &fixture_manifest, case)?;
    }
    for case in &COMBINED_CASES {
        check_fixture_compiles(&runner, &fixture_manifest, case.package, case.features)?;
        assert_combined_graph(&runner, &fixture_manifest, case)?;
    }
    for feature_args in ROOT_LIBRARY_CASES {
        check_root_library(&runner, &root_manifest, feature_args)?;
    }
    for case in &CASES {
        run_fixture_tests(&runner, &fixture_manifest, case)?;
    }
    Ok(())
}

/// Returns the shared fixture build directory under the repository's
/// `target/` tree.
///
/// It is deliberately separate from the harness's own target directory
/// (`target/feature-isolation/harness`), so the outer `cargo test` process
/// cannot hold a target lock that the nested builds need.
fn feature_target_dir(workspace: &Path) -> PathBuf {
    workspace.join("../../target/feature-isolation")
}

/// Compiles a fixture's library without its dev-dependencies.
///
/// This is the compile-time isolation check: the fixture's own Diesel
/// declaration has no backend feature, so the connection type must come from
/// `diesel-cte-ext`.
fn check_fixture_compiles(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    package: &str,
    features: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    let args = with_features(
        vec!["check", "--lib", "-p", package, "--locked", "--offline"],
        features,
    );
    runner.run(fixture_manifest, &args)?;
    Ok(())
}

/// Compiles the root library with the given feature selection.
fn check_root_library(
    runner: &CargoRunner<'_>,
    root_manifest: &Path,
    feature_args: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    let mut args = vec!["check", "--lib"];
    args.extend_from_slice(feature_args);
    args.extend(["--locked", "--offline"]);
    runner.run(root_manifest, &args)?;
    Ok(())
}

/// Appends a Cargo `--features` argument when a case selects extra features.
fn with_features<'a>(mut args: Vec<&'a str>, features: &'a [&'a str]) -> Vec<&'a str> {
    if !features.is_empty() {
        args.push("--features");
        args.extend_from_slice(features);
    }
    args
}

/// Resolves a fixture's normal dependency graph.
fn fixture_tree(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    package: &str,
    features: &[&str],
) -> Result<PackageTree, Box<dyn std::error::Error>> {
    let args = with_features(
        vec![
            "tree",
            "-p",
            package,
            "--edges",
            "normal",
            "--locked",
            "--offline",
            "--prefix",
            "none",
            "--format",
            "{p}|{f}",
        ],
        features,
    );
    let output = runner.run(fixture_manifest, &args)?;
    Ok(parse_package_tree(&String::from_utf8_lossy(&output.stdout)))
}

/// Asserts a single-backend fixture's graph shape.
fn assert_single_backend_graph(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    case: &Case,
) -> Result<(), Box<dyn std::error::Error>> {
    let tree = fixture_tree(runner, fixture_manifest, case.package, &[])?;
    assert_package_present(&tree, "diesel-cte-ext")?;
    match case.backend {
        "postgres" => assert_package_absent(&tree, "libsqlite3-sys", case.package)?,
        "sqlite" => {
            assert_package_absent(&tree, "pq-sys", case.package)?;
            assert_package_absent(&tree, "tokio-postgres", case.package)?;
        }
        backend => {
            return Err(format!("fixture {} names unknown backend {backend}", case.package).into());
        }
    }
    assert_diesel_backends(case.package, &tree, &[case.backend])?;
    assert_async_state(case.package, &tree, case.is_async, &[case.backend])
}

/// Asserts a combined-backend fixture's graph shape.
fn assert_combined_graph(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    case: &CombinedCase,
) -> Result<(), Box<dyn std::error::Error>> {
    let tree = fixture_tree(runner, fixture_manifest, case.package, case.features)?;
    assert_package_present(&tree, "diesel-cte-ext")?;
    assert_diesel_backends(case.package, &tree, &["postgres", "sqlite"])?;
    assert_async_state(case.package, &tree, case.is_async, &["postgres", "sqlite"])
}

/// Fails when a package is absent from a fixture's normal graph.
fn assert_package_present(
    tree: &PackageTree,
    package: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    if tree.contains_key(package) {
        return Ok(());
    }
    Err(format!("{package} is missing from the fixture's normal dependency graph").into())
}

/// Fails when a package the fixture must not pull in is present.
fn assert_package_absent(
    tree: &PackageTree,
    package: &str,
    fixture: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let Some(features) = tree.get(package) else {
        return Ok(());
    };
    Err(format!(
        "fixture {fixture} must not select {package} in its normal graph; \
         features {features:?}"
    )
    .into())
}

/// Asserts that Diesel enables exactly the expected backend features.
fn assert_diesel_backends(
    fixture: &str,
    tree: &PackageTree,
    expected: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    let features = tree
        .get("diesel")
        .ok_or_else(|| format!("diesel is missing from the {fixture} normal graph"))?;
    for backend in ["postgres", "sqlite"] {
        let is_expected = expected.contains(&backend);
        let is_present = features.contains(backend);
        if is_present != is_expected {
            return Err(format!(
                "fixture {fixture}: diesel feature {backend} is {is_present}, \
                 expected {is_expected}; features {features:?}"
            )
            .into());
        }
    }
    Ok(())
}

/// Asserts that `diesel-async` appears exactly when `async` is selected, with
/// the expected backends and without the others.
fn assert_async_state(
    fixture: &str,
    tree: &PackageTree,
    is_async: bool,
    expected_backends: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    match (is_async, tree.get("diesel-async")) {
        (false, Some(features)) => Err(format!(
            "fixture {fixture} is synchronous but the normal graph contains \
             diesel-async with {features:?}"
        )
        .into()),
        (false, None) => Ok(()),
        (true, None) => {
            Err(format!("fixture {fixture} selects async but diesel-async is absent").into())
        }
        (true, Some(features)) => assert_async_features(fixture, features, expected_backends),
    }
}

/// Asserts the features enabled on `diesel-async` for an async fixture.
fn assert_async_features(
    fixture: &str,
    features: &BTreeSet<String>,
    expected_backends: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    for required in ["tokio", "async-connection-wrapper"] {
        if !features.contains(required) {
            return Err(format!(
                "fixture {fixture}: diesel-async is missing feature {required}; \
                 features {features:?}"
            )
            .into());
        }
    }
    for backend in ["postgres", "sqlite"] {
        let is_expected = expected_backends.contains(&backend);
        let is_present = features.contains(backend);
        if is_present != is_expected {
            return Err(format!(
                "fixture {fixture}: diesel-async backend {backend} is \
                 {is_present}, expected {is_expected}; features {features:?}"
            )
            .into());
        }
    }
    Ok(())
}

/// Runs a single-backend fixture's library tests, which execute a CTE through
/// its connection.
fn run_fixture_tests(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    case: &Case,
) -> Result<(), Box<dyn std::error::Error>> {
    if case.backend == "postgres" && !runner.is_set("PG_EMBEDDED_WORKER") {
        return Err("PG_EMBEDDED_WORKER is unset; run `make test-feature-isolation`".into());
    }
    let args = vec!["test", "--lib", "-p", case.package, "--locked", "--offline"];
    runner.run(fixture_manifest, &args)?;
    Ok(())
}

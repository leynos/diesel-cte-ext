//! The feature-matrix implementation, compiled only for the harness test
//! target.

use std::{
    env,
    path::{Path, PathBuf},
};

use crate::{
    assertions::{
        FixtureName, GraphFixture, assert_async_state, assert_diesel_backends,
        assert_package_absent, assert_package_present,
    },
    cargo::{CargoRunner, EnvReader},
    manifest::Manifest,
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

/// A case exercising the crate's default feature set.
struct DefaultCase {
    /// Extra fixture features.
    features: &'static [&'static str],
    /// Whether the fixture selects async.
    is_async: bool,
}

/// The default and default-plus-async graph cases.
const DEFAULT_CASES: [DefaultCase; 2] = [
    DefaultCase {
        features: &[],
        is_async: false,
    },
    DefaultCase {
        features: &["async"],
        is_async: true,
    },
];

/// Fixtures whose trybuild cases prove an unselected feature gains nothing.
const FEATURE_ABSENCE_PACKAGES: [&str; 3] = [
    "feature-absence",
    "feature-absence-postgres",
    "feature-absence-sync",
];

/// Root-library feature sets that must compile without a fixture.
const ROOT_LIBRARY_CASES: [&[&str]; 2] = [
    &["--no-default-features"],
    &["--no-default-features", "--features", "async"],
];

impl FixtureName for Case {
    fn name(&self) -> &'static str {
        self.package
    }
}

impl FixtureName for CombinedCase {
    fn name(&self) -> &'static str {
        self.package
    }
}

impl FixtureName for DefaultCase {
    fn name(&self) -> &'static str {
        "defaults"
    }
}

impl GraphFixture for CombinedCase {
    fn features(&self) -> &[&str] {
        self.features
    }

    fn is_async(&self) -> bool {
        self.is_async
    }
}

impl GraphFixture for DefaultCase {
    fn features(&self) -> &[&str] {
        self.features
    }

    fn is_async(&self) -> bool {
        self.is_async
    }
}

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
        check_fixture_compiles(&runner, &fixture_manifest, case, &[])?;
        assert_single_backend_graph(&runner, &fixture_manifest, case)?;
    }
    for case in &COMBINED_CASES {
        check_fixture_compiles(&runner, &fixture_manifest, case, case.features)?;
        assert_both_backends_graph(&runner, &fixture_manifest, case)?;
    }
    assert_default_feature_list(&root_manifest)?;
    for case in &DEFAULT_CASES {
        check_fixture_compiles(&runner, &fixture_manifest, case, case.features)?;
        assert_both_backends_graph(&runner, &fixture_manifest, case)?;
    }
    for feature_args in ROOT_LIBRARY_CASES {
        check_root_library(&runner, &root_manifest, feature_args)?;
    }
    for case in &CASES {
        run_fixture_tests(&runner, &fixture_manifest, case)?;
    }
    for package in FEATURE_ABSENCE_PACKAGES {
        run_feature_absence_check(&runner, &fixture_manifest, package)?;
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
    fixture: &impl FixtureName,
    features: &[&str],
) -> Result<(), Box<dyn std::error::Error>> {
    let args = with_features(
        vec![
            "check",
            "--lib",
            "-p",
            fixture.name(),
            "--locked",
            "--offline",
        ],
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
    fixture: &impl FixtureName,
    features: &[&str],
) -> Result<PackageTree, Box<dyn std::error::Error>> {
    let args = with_features(
        vec![
            "tree",
            "-p",
            fixture.name(),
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
    let tree = fixture_tree(runner, fixture_manifest, case, &[])?;
    assert_package_present(&tree, "diesel-cte-ext")?;
    match case.backend {
        "postgres" => assert_package_absent(&tree, "libsqlite3-sys", case)?,
        "sqlite" => {
            assert_package_absent(&tree, "pq-sys", case)?;
            assert_package_absent(&tree, "tokio-postgres", case)?;
        }
        backend => {
            return Err(format!("fixture {} names unknown backend {backend}", case.name()).into());
        }
    }
    assert_diesel_backends(case, &tree, &[case.backend])?;
    assert_async_state(case, &tree, case.is_async, &[case.backend])
}

/// Asserts a fixture graph that expects both Diesel backends.
fn assert_both_backends_graph(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    fixture: &impl GraphFixture,
) -> Result<(), Box<dyn std::error::Error>> {
    let tree = fixture_tree(runner, fixture_manifest, fixture, fixture.features())?;
    assert_package_present(&tree, "diesel-cte-ext")?;
    assert_diesel_backends(fixture, &tree, &["postgres", "sqlite"])?;
    assert_async_state(fixture, &tree, fixture.is_async(), &["postgres", "sqlite"])
}

/// Asserts that the root manifest keeps both backends in its default set.
///
/// The assertion parses the `[features]` table rather than searching the file:
/// a comment could contain the expected text, and an extra feature in the real
/// list must fail even when the default backend pair is still present.
fn assert_default_feature_list(root_manifest: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let text = std::fs::read_to_string(root_manifest)?;
    let defaults = Manifest::new(&text)
        .default_features()
        .map_err(|error| format!("{}: {error}", root_manifest.display()))?;
    let expected = ["sqlite", "postgres"];
    if defaults.iter().map(String::as_str).eq(expected) {
        return Ok(());
    }
    Err(format!(
        "{} declares default = {defaults:?}, expected {expected:?}",
        root_manifest.display()
    )
    .into())
}

/// Proves an unselected backend or `async` gains no extension.
///
/// Each fixture compiles the types behind the unselected feature and its
/// trybuild case requires a failure, keeping the complement of the runtime
/// rotation inside the same gate.
fn run_feature_absence_check(
    runner: &CargoRunner<'_>,
    fixture_manifest: &Path,
    package: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let args = vec![
        "test",
        "--test",
        "feature_absence",
        "-p",
        package,
        "--locked",
        "--offline",
    ];
    runner.run(fixture_manifest, &args)?;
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

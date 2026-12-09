//! Parsing for the `cargo tree` output used by the feature matrix.

use std::collections::{BTreeMap, BTreeSet};

/// A normal dependency graph keyed by package name, with enabled features.
pub(crate) type PackageTree = BTreeMap<String, BTreeSet<String>>;

/// Parses `cargo tree --prefix none --format '{p}|{f}'` output.
///
/// A package can appear more than once in a de-duplicated tree, so feature
/// sets are merged rather than replaced.
pub(crate) fn parse_package_tree(tree: &str) -> PackageTree {
    let mut packages = PackageTree::new();
    for line in tree.lines() {
        let Some((package, features)) = line.split_once('|') else {
            continue;
        };
        let Some(name) = package.split_whitespace().next() else {
            continue;
        };
        packages
            .entry(name.to_owned())
            .or_default()
            .extend(parse_features(features));
    }
    packages
}

/// Parses the comma-separated feature field, dropping Cargo's dedupe marker.
fn parse_features(features: &str) -> BTreeSet<String> {
    features
        .trim_end_matches(" (*)")
        .split(',')
        .map(str::trim)
        .filter(|feature| !feature.is_empty())
        .map(str::to_owned)
        .collect()
}

#[cfg(test)]
mod tests {
    //! Parser tests for the feature matrix.

    use super::*;

    /// Verifies the parser against representative `cargo tree` output.
    ///
    /// A de-duplicated tree can repeat a package with a subset of its features,
    /// and a package with no features leaves the field empty.
    #[test]
    fn the_tree_parser_merges_duplicate_package_lines() {
        let tree = concat!(
            "app v0.0.0|postgres\n",
            "lib v1.0.0|\n",
            "diesel v2.3.14|postgres,sqlite\n",
            "diesel v2.3.14|postgres (*)\n",
            "[build-dependencies]\n",
        );
        let packages = parse_package_tree(tree);

        let diesel = packages.get("diesel").expect("diesel line");
        let expected = BTreeSet::from(["postgres".to_owned(), "sqlite".to_owned()]);
        assert_eq!(diesel, &expected, "diesel feature set");
        assert!(
            packages.get("lib").is_some_and(BTreeSet::is_empty),
            "a package with no features is present with an empty set"
        );
        assert!(
            !packages.contains_key("[build-dependencies]"),
            "section headers are skipped"
        );
    }
}

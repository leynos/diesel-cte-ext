//! Downstream feature-isolation matrix for the published manifest.
//!
//! The root package's dev-dependencies enable both Diesel backends and the
//! async stack, so a root-level `cargo tree` cannot prove that a consumer sees
//! only what it selected. This harness drives the fixture crates beside it in
//! the virtual workspace under `tests/feature_isolation/`, checks the normal
//! dependency graphs, and runs a recursive CTE through the selected connection
//! type.
//!
//! Run it with `make test-feature-isolation`. The matrix test is ignored by
//! default because it spawns nested Cargo builds and embedded PostgreSQL
//! clusters.

#[cfg(test)]
mod assertions;
#[cfg(test)]
mod cargo;
#[cfg(test)]
mod manifest;
#[cfg(test)]
mod matrix;
#[cfg(test)]
mod tree;

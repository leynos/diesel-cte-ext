//! Cargo invocation helpers for the feature matrix.

use std::{
    env,
    ffi::OsString,
    path::Path,
    process::{Command, Output},
};

/// Runs Cargo for a manifest with the matrix's target directory and offline
/// lockfile, returning its output on success.
pub(crate) fn run_cargo(
    manifest: &Path,
    target_dir: &Path,
    args: &[&str],
) -> Result<Output, Box<dyn std::error::Error>> {
    let (subcommand, rest) = args
        .split_first()
        .ok_or("a Cargo invocation needs a subcommand")?;
    let output = Command::new(cargo_program())
        .arg(subcommand)
        .arg("--manifest-path")
        .arg(manifest)
        .args(rest)
        .env("CARGO_TARGET_DIR", target_dir)
        .env("CARGO_TERM_COLOR", "never")
        .output()?;
    if output.status.success() {
        return Ok(output);
    }

    Err(format!(
        "`cargo {}` failed for {}:\n{}",
        args.join(" "),
        manifest.display(),
        String::from_utf8_lossy(&output.stderr)
    )
    .into())
}

/// Returns the Cargo executable, preferring the one that launched the tests.
fn cargo_program() -> OsString {
    env::var_os("CARGO").unwrap_or_else(|| OsString::from("cargo"))
}

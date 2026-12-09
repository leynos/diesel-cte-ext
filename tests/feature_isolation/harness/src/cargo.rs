//! Cargo invocation helpers for the feature matrix.

use std::{
    ffi::OsString,
    path::{Path, PathBuf},
    process::{Command, Output},
};

/// Reads an environment variable by name.
pub(crate) type EnvReader<'a> = dyn Fn(&str) -> Option<OsString> + 'a;

/// Runs nested Cargo commands with the matrix's target directory and an
/// injected environment reader.
pub(crate) struct CargoRunner<'a> {
    target_dir: PathBuf,
    env: &'a EnvReader<'a>,
}

impl<'a> CargoRunner<'a> {
    /// Creates a runner for `target_dir`, reading variables through `env`.
    pub(crate) fn new(target_dir: PathBuf, env: &'a EnvReader<'a>) -> Self {
        Self { target_dir, env }
    }

    /// Returns whether a variable is set to a non-empty value.
    pub(crate) fn is_set(&self, name: &str) -> bool {
        (self.env)(name).is_some_and(|value| !value.is_empty())
    }

    /// Runs Cargo for a manifest, returning its output on success.
    pub(crate) fn run(
        &self,
        manifest: &Path,
        args: &[&str],
    ) -> Result<Output, Box<dyn std::error::Error>> {
        let (subcommand, rest) = args
            .split_first()
            .ok_or("a Cargo invocation needs a subcommand")?;
        let output = Command::new(self.program())
            .arg(subcommand)
            .arg("--manifest-path")
            .arg(manifest)
            .args(rest)
            .env("CARGO_TARGET_DIR", &self.target_dir)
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

    /// Returns the Cargo executable, preferring the one that launched the
    /// tests.
    fn program(&self) -> OsString {
        (self.env)("CARGO").unwrap_or_else(|| OsString::from("cargo"))
    }
}

#[cfg(test)]
mod tests {
    //! Environment seam tests for the Cargo runner.

    use super::*;

    /// Returns an environment reader over a fixed table of values.
    fn reader(
        values: &'static [(&'static str, &'static str)],
    ) -> impl Fn(&str) -> Option<OsString> {
        move |name| {
            values
                .iter()
                .find(|(key, _)| *key == name)
                .map(|(_, value)| OsString::from(value))
        }
    }

    /// Builds a runner over the fixture target directory.
    fn runner<'a>(env: &'a EnvReader<'a>) -> CargoRunner<'a> {
        CargoRunner::new(PathBuf::from("target"), env)
    }

    /// Verifies the fallback when the launcher is absent.
    #[test]
    fn cargo_falls_back_when_the_launcher_is_absent() {
        let env = reader(&[]);
        assert_eq!(
            runner(&env).program(),
            OsString::from("cargo"),
            "the fallback executable"
        );
    }

    /// Verifies that the launcher and set variables come from the injected
    /// reader, including the empty-value case.
    #[test]
    fn cargo_reads_launcher_and_set_variables_through_the_reader() {
        let env = reader(&[
            ("CARGO", "/opt/cargo"),
            ("PG_EMBEDDED_WORKER", "/tmp/worker"),
            ("EMPTY", ""),
        ]);
        let runner = runner(&env);

        assert_eq!(
            runner.program(),
            OsString::from("/opt/cargo"),
            "the injected launcher"
        );
        assert!(runner.is_set("PG_EMBEDDED_WORKER"), "a set worker path");
        assert!(!runner.is_set("EMPTY"), "an empty value is not set");
        assert!(!runner.is_set("MISSING"), "an absent value is not set");
    }
}

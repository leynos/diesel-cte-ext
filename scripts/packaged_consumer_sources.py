"""Reject dependency substitution while retaining the shared Cargo cache.

Check the child configuration for packaged_consumer_runner before resolution.
Raise packaged_consumer_checks.QualificationError on overrides and return
sanitized lockfile rows so the runner can record unexpected sources safely."""

from __future__ import annotations

import tomllib
from pathlib import Path

from packaged_consumer_checks import QualificationError

CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"


def _check_config(path: Path) -> None:
    """Reject source substitutions and includes that can hide further settings."""
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    if config.keys() & {"patch", "paths", "source", "include"}:
        raise QualificationError(f"Cargo source overrides or includes in {path}")


def _check_launcher(command: list[str], env: dict[str, str]) -> None:
    """Reject command-line and environment source overrides."""
    if any(arg.startswith("--config") for arg in command):
        raise QualificationError("Cargo --config overrides are not supported")
    if any(key.startswith(("CARGO_SOURCE_", "CARGO_PATCH_")) for key in env):
        raise QualificationError("Cargo source override in environment")


def check_configuration(consumer: Path, env: dict[str, str], command: list[str]) -> None:
    """Check Cargo configuration before resolving an independent consumer.

    Parameters
    ----------
    consumer : Path
        Absolute working directory of the extracted fixture.
    env : dict
        Environment passed to Cargo, including any shared home selection.
    command : list
        Cargo launcher and arguments.

    Raises
    ------
    QualificationError
        If the Cargo home is unknown or configuration could replace sources.
    """
    _check_launcher(command, env)
    if env.get("CARGO_HOME"):
        home = Path(env["CARGO_HOME"])
    elif env.get("HOME") and Path(env["HOME"]).is_absolute():
        home = Path(env["HOME"]) / ".cargo"
    else:
        raise QualificationError("expected CARGO_HOME or an absolute HOME")
    locations = [consumer / home, consumer / ".cargo"]
    locations.extend(parent / ".cargo" for parent in consumer.parents)
    for location in locations:
        _check_config(location / "config")
        _check_config(location / "config.toml")


def classify_sources(text: str, case_name: str) -> tuple[list[str], list[str]]:
    """Classify lockfile sources without publishing arbitrary URLs.

    Parameters
    ----------
    text : str
        Cargo lockfile contents.
    case_name : str
        Fixture suffix identifying the sole local consumer.

    Returns
    -------
    tuple[list[str], list[str]]
        Sanitized diagnostic rows and names violating the source policy.

    Raises
    ------
    tomllib.TOMLDecodeError
        If the lockfile is malformed.
    KeyError
        If required package fields are missing.
    """
    packages = tomllib.loads(text)["package"]
    lines = []
    unexpected = []
    for package in packages:
        name = package["name"]
        source = package.get("source")
        local = name in {"diesel-cte-ext", f"packaged-{case_name}"}
        expected = None if local else CRATES_IO
        if source != expected:
            unexpected.append(name)
        # Never publish an arbitrary source URL in the diagnostics.
        origin = "unexpected" if source != expected else source or "path"
        lines.append(f"{name} {package['version']} {origin}")
    return lines, unexpected

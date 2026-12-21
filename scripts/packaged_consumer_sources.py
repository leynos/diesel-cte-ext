"""Reject Cargo source overrides without replacing the shared package cache."""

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
        If configuration could substitute dependency sources.
    """
    _check_launcher(command, env)
    home = Path(env.get("CARGO_HOME") or Path.home() / ".cargo")
    locations = [consumer / home, consumer / ".cargo"]
    locations.extend(parent / ".cargo" for parent in consumer.parents)
    for location in locations:
        _check_config(location / "config")
        _check_config(location / "config.toml")


def record_sources(lockfile: Path, case_name: str, report: Path) -> None:
    """Record all resolved sources and reject unexpected local or remote crates.

    Parameters
    ----------
    lockfile : Path
        Newly generated resolver output.
    case_name : str
        Fixture suffix identifying the sole local consumer.
    report : Path
        Per-case diagnostic file owned by the caller.

    Raises
    ------
    QualificationError
        If any third-party dependency did not resolve from crates.io.
    """
    packages = tomllib.loads(lockfile.read_text(encoding="utf-8"))["package"]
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
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if unexpected:
        raise QualificationError(f"unexpected Cargo sources for {unexpected}")

"""Validate dependency examples against historical and current release contracts.

These helpers are internal to the documentation gate. The entrypoint composes
TOML interpretation with inventory and command checks, and this module owns the
version, feature and direct-dependency semantics of the maintained examples.
"""

import tomllib
from pathlib import Path
from typing import Any

from documentation_contracts import registry
from documentation_contracts.loader import DOCUMENTS, Example


def require_language(example: Example, allowed: tuple[str, ...], reason: str) -> None:
    """Keep supported fence languages explicit for each semantic disposition.

    Parameters
    ----------
    example : Example
        Parsed maintained example retaining its body and source location.
    allowed : tuple[str, ...]
        Fence language strings permitted by this semantic disposition.
    reason : str
        Failed expectation to include in the source-located diagnostic.

    Raises
    ------
    ValueError
        The example uses a language outside its semantic disposition.
    """
    if example.language not in allowed:
        raise example.fail(reason)


def parsed_dependencies(example: Example) -> dict[str, Any]:
    """Load a TOML dependency table and retain the documented error location.

    Parameters
    ----------
    example : Example
        Parsed maintained example retaining its body and source location.

    Returns
    -------
    dict[str, Any]
        The maintained example dependency table.

    Raises
    ------
    ValueError
        The language, TOML syntax or dependency table is invalid.
    """
    require_language(example, ("toml",), "expected TOML dependency declaration")
    try:
        manifest = tomllib.loads(example.body)
    except tomllib.TOMLDecodeError as error:
        raise example.fail(f"malformed TOML: {error}") from error
    match manifest.get("dependencies"):
        case dict() as dependencies:
            return dependencies
        case _:
            raise example.fail("dependency declarations must form a TOML table")


def validate_quickstart_dependencies(
    dependencies: dict[str, Any],
    example: Example,
) -> None:
    """Keep the quickstart's direct Diesel dependency aligned with its examples.

    Parameters
    ----------
    dependencies : dict[str, Any]
        Parsed dependency table from a maintained TOML example.
    example : Example
        Parsed maintained example retaining its body and source location.

    Raises
    ------
    ValueError
        The quickstart omits its required direct Diesel declaration.
    """
    if example.identifier != "readme-dependency":
        return
    expected = {"version": "2.4", "default-features": False, "features": ["postgres"]}
    if dependencies.get("diesel", {}) != expected:
        raise example.fail("quickstart must declare Diesel 2.4 PostgreSQL directly")


def live_dependency_matches(
    package: dict[str, Any],
    identifier: str,
    dependency: dict[str, Any],
) -> bool:
    """Check a live declaration against the candidate and selected backend.

    Parameters
    ----------
    package : dict[str, Any]
        Parsed root Cargo manifest with package, dependency and feature tables.
    identifier : str
        Stable identifier of a registered maintained example.
    dependency : dict[str, Any]
        Parsed diesel-cte-ext dependency declaration.

    Returns
    -------
    bool
        Whether version, feature selection and defaults match the current candidate.
    """
    features, defaults = registry.MANIFESTS[identifier]
    version = package["package"]["version"]
    allowed = {"=" + version} if "-" in version else {"0.4", version, "=" + version}
    if dependency["version"] not in allowed:
        return False
    if set(dependency.get("features", [])) != set(features):
        return False
    if dependency.get("default-features", True) != defaults:
        return False
    return set(features).issubset(package["features"])


def dependency_matches(
    package: dict[str, Any],
    identifier: str,
    dependency: dict[str, Any],
) -> bool:
    """Apply the historical or current dependency contract to a declaration.

    Parameters
    ----------
    package : dict[str, Any]
        Parsed root Cargo manifest with package, dependency and feature tables.
    identifier : str
        Stable identifier of a registered maintained example.
    dependency : dict[str, Any]
        Parsed diesel-cte-ext dependency declaration.

    Returns
    -------
    bool
        Whether the declaration satisfies its historical or live disposition.
    """
    if identifier in registry.HISTORICAL:
        return dependency["version"] == "0.3" and set(
            dependency.get("features", [])
        ) == set(registry.HISTORICAL[identifier])
    return live_dependency_matches(package, identifier, dependency)


def validate_manifest(package: dict[str, Any], example: Example) -> None:
    """Compare parsed dependency declarations with their historical or live role.

    Parameters
    ----------
    package : dict[str, Any]
        Parsed root Cargo manifest with package, dependency and feature tables.
    example : Example
        Parsed maintained example retaining its body and source location.

    Raises
    ------
    ValueError
        The dependency declaration is malformed or violates its disposition.
    """
    dependencies = parsed_dependencies(example)
    validate_quickstart_dependencies(dependencies, example)
    try:
        valid = dependency_matches(
            package, example.identifier, dependencies["diesel-cte-ext"]
        )
    except (KeyError, AttributeError, TypeError) as error:
        raise example.fail("missing or malformed dependency declaration") from error
    if not valid:
        raise example.fail(
            "dependency version, backend, defaults or async migration contract changed"
        )


def validate_backend_features(features: dict[str, list[str]], backend: str) -> None:
    """Require the synchronous backend edge and its weak optional async edge.

    Parameters
    ----------
    features : dict[str, list[str]]
        Cargo feature declarations to check against the backend contract.
    backend : str
        Backend name, either postgres or sqlite.

    Raises
    ------
    ValueError
        Backend declarations enable edges outside the accepted contract.
    """
    expected = {f"diesel/{backend}", f"diesel-async?/{backend}"}
    if set(features[backend]) != expected:
        raise ValueError(
            f"Cargo.toml: {backend} must select only its backend and weak async edge"
        )


def validate_package(package: dict[str, Any]) -> None:
    """Check the package-wide MSRV and independent backend feature contracts.

    Parameters
    ----------
    package : dict[str, Any]
        Parsed root Cargo manifest with package, dependency and feature tables.

    Raises
    ------
    ValueError
        The package MSRV, defaults or optional backend activation has changed.
    """
    if package["package"]["rust-version"] != "1.88":
        raise ValueError("Cargo.toml: package-wide Rust 1.88 contract changed")
    features = package["features"]
    for backend in ("postgres", "sqlite"):
        validate_backend_features(features, backend)
    validate_activation(features)


def validate_activation(features: dict[str, list[str]]) -> None:
    """Check which features activate the optional asynchronous dependency.

    Parameters
    ----------
    features : dict[str, list[str]]
        Root Cargo feature table after validation of both backend edges.

    Raises
    ------
    ValueError
        Defaults include more or fewer than both synchronous backends, or
        the async feature no longer selects its optional dependency.
    """
    if set(features["default"]) != {"sqlite", "postgres"}:
        raise ValueError("Cargo.toml: default must select only sqlite and postgres")
    if "dep:diesel-async" not in features["async"]:
        raise ValueError("Cargo.toml: async must activate dep:diesel-async")


def validate_msrv_documents(root: Path) -> None:
    """Require the maintained guides to state the checked package MSRV.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.

    Raises
    ------
    ValueError
        A maintained guide no longer states the package MSRV.
    OSError
        Required repository files cannot be read.
    UnicodeDecodeError
        A maintained input is not valid UTF-8.
    """
    for name in DOCUMENTS:
        if "Rust 1.88" not in (root / name).read_text(encoding="utf-8"):
            raise ValueError(f"{name}: Rust 1.88 MSRV guarantee is missing")

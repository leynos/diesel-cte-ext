"""Validate normal dependency graphs of packaged consumer fixtures.

The verifier requires one Diesel 2.4.x family, exact extension features and
the selected native database dependency. Async fixtures additionally require
``diesel-async`` 0.10.x for the chosen backend and Tokio. Synchronous graphs
must omit the async stack, and no single-backend graph may pull the other
backend's native driver or packages.
"""

from __future__ import annotations

import dataclasses
import re

from packaged_consumer_checks import CaseSpec, QualificationError

CROSS_BACKEND_PACKAGES = {
    "sqlite": (
        "pq-sys",
        "tokio-postgres",
        "postgres-protocol",
        "postgres-types",
    ),
    "postgres": ("libsqlite3-sys",),
}
ASYNC_STACK_PACKAGES = ("diesel-async", "tokio", "tokio-postgres")


@dataclasses.dataclass(frozen=True)
class PackageVersion:
    """Represent a package merged from Cargo tree output.

    Parameters
    ----------
    name : str
        Cargo package name.
    version : str
        Selected version.
    features : frozenset[str]
        Union of displayed features for repeated entries.
    """

    name: str
    version: str
    features: frozenset[str]


def parse_tree(output: str) -> list[PackageVersion]:
    """Parse Cargo ``{p}|{f}`` output, including ASCII tree branches.

    Repeated name/version entries merge their features, including entries
    marked ``(*)``.

    Parameters
    ----------
    output : str
        Formatted normal dependency tree.

    Returns
    -------
    list[PackageVersion]
        One entry per distinct package name and version.
    """
    packages: dict[tuple[str, str], set[str]] = {}
    for raw_line in output.splitlines():
        line = raw_line.lstrip(" │├└─|-`")
        match = re.fullmatch(r"(\S+) v(\S+)(?:\s+\(.*\))?\|(.*)", line)
        if match:
            name, version, flags = match.groups()
            features = flags.removesuffix("(*)").strip().split(",")
            packages.setdefault((name, version), set()).update(
                flag.strip() for flag in features if flag.strip()
            )
    return [
        PackageVersion(name, version, frozenset(features))
        for (name, version), features in packages.items()
    ]


def packages_named(
    packages: list[PackageVersion], name: str
) -> list[PackageVersion]:
    """Select all entries with a package name.

    Parameters
    ----------
    packages : list[PackageVersion]
        Parsed tree entries.
    name : str
        Cargo package name.

    Returns
    -------
    list[PackageVersion]
        Matching entries, including multiple versions.
    """
    return [package for package in packages if package.name == name]


def version_tuple(version: str) -> tuple[int, ...]:
    """Parse leading numeric dotted version components.

    Parameters
    ----------
    version : str
        Version text, optionally with suffixes.

    Returns
    -------
    tuple[int, ...]
        Numeric prefix, for example ``(0, 39, 1)``.
    """
    parts = []
    for item in version.split("."):
        digits = re.match(r"^\d+", item)
        if not digits:
            break
        parts.append(int(digits.group(0)))
    return tuple(parts)


def require_one(
    packages: list[PackageVersion], name: str, case: CaseSpec
) -> PackageVersion:
    """Require a unique package entry.

    Parameters
    ----------
    packages : list[PackageVersion]
        Parsed normal tree.
    name : str
        Required package name.
    case : CaseSpec
        Fixture identity for error context.

    Returns
    -------
    PackageVersion
        Sole matching entry.

    Raises
    ------
    QualificationError
        The package is missing or ambiguous.
    """
    matches = packages_named(packages, name)
    if len(matches) != 1:
        found = [package.version for package in matches]
        raise QualificationError(
            f"{case.name}: expected one {name} package, found {found}"
        )
    return matches[0]


def verify_sqlite(case: CaseSpec, sqlite: PackageVersion) -> None:
    """Check SQLite version and bundled-feature expectations.

    Parameters
    ----------
    case : CaseSpec
        Fixture contract.
    sqlite : PackageVersion
        Selected ``libsqlite3-sys`` entry.

    Raises
    ------
    QualificationError
        The version or ``bundled`` feature violates the fixture contract.
    """
    if version_tuple(sqlite.version) < (0, 39, 0):
        raise QualificationError(
            f"{case.name}: libsqlite3-sys {sqlite.version} is below 0.39"
        )
    if not case.bundled and "bundled" in sqlite.features:
        raise QualificationError(f"{case.name}: system SQLite must not be bundled")
    if case.bundled:
        if not sqlite.version.startswith("0.39."):
            raise QualificationError(
                f"{case.name}: bundled fixture requires libsqlite3-sys 0.39.x, "
                f"selected {sqlite.version}"
            )
        if "bundled" not in sqlite.features:
            raise QualificationError(
                f"{case.name}: libsqlite3-sys must enable bundled; "
                f"features {sorted(sqlite.features)}"
            )


def _forbidden_packages(case: CaseSpec) -> tuple[str, ...]:
    """Return package names that must not appear in a case's normal tree."""
    forbidden = list(CROSS_BACKEND_PACKAGES[case.backend])
    if not case.is_async:
        forbidden.extend(ASYNC_STACK_PACKAGES)
    return tuple(dict.fromkeys(forbidden))


def _expected_extension_features(case: CaseSpec) -> frozenset[str]:
    """Return the exact ``diesel-cte-ext`` features a fixture selects."""
    if case.is_async:
        return frozenset({case.backend, "async"})
    return frozenset({case.backend})


def _verify_async_driver(
    case: CaseSpec, packages: list[PackageVersion]
) -> dict[str, str]:
    """Require the compatible async driver, runtime and backend feature."""
    async_driver = require_one(packages, "diesel-async", case)
    if not async_driver.version.startswith("0.10."):
        raise QualificationError(
            f"{case.name}: expected diesel-async 0.10.x, selected "
            f"{async_driver.version}"
        )
    other = "postgres" if case.backend == "sqlite" else "sqlite"
    if case.backend not in async_driver.features or other in async_driver.features:
        raise QualificationError(
            f"{case.name}: diesel-async features {sorted(async_driver.features)} "
            f"must select only {case.backend}"
        )
    tokio = require_one(packages, "tokio", case)
    selected = {"diesel-async": async_driver.version, "tokio": tokio.version}
    if case.backend == "postgres":
        selected["tokio-postgres"] = require_one(
            packages, "tokio-postgres", case
        ).version
    return selected


def verify_tree(
    case: CaseSpec, packages: list[PackageVersion], expected_version: str
) -> dict[str, str]:
    """Check backend isolation and return selected dependency versions.

    The normal tree must contain Diesel 2.4.x and exactly the requested
    backend on the candidate. SQLite requires ``libsqlite3-sys >= 0.39``;
    bundled SQLite additionally requires 0.39.x with ``bundled`` enabled.
    Async cases require ``diesel-async`` 0.10.x for the selected backend and
    Tokio; synchronous cases must omit async packages. Other-backend drivers
    are forbidden in every single-backend graph.

    Parameters
    ----------
    case : CaseSpec
        Backend, async and SQLite expectations.
    packages : list[PackageVersion]
        Parsed ``cargo tree --edges normal`` entries.
    expected_version : str
        Candidate package version.

    Returns
    -------
    dict[str, str]
        Selected Diesel, async and native-driver versions.

    Raises
    ------
    QualificationError
        Any package, version, or feature contract fails.
    """
    cte = require_one(packages, "diesel-cte-ext", case)
    if cte.version != expected_version:
        raise QualificationError(
            f"{case.name}: diesel-cte-ext {cte.version} != {expected_version}"
        )
    expected_features = _expected_extension_features(case)
    if cte.features != expected_features:
        raise QualificationError(
            f"{case.name}: diesel-cte-ext features {sorted(cte.features)} "
            f"must be exactly {sorted(expected_features)}"
        )

    diesel = require_one(packages, "diesel", case)
    if not diesel.version.startswith("2.4."):
        raise QualificationError(
            f"{case.name}: expected Diesel 2.4.x, selected {diesel.version}"
        )
    other = "postgres" if case.backend == "sqlite" else "sqlite"
    if case.backend not in diesel.features or other in diesel.features:
        raise QualificationError(
            f"{case.name}: Diesel features {sorted(diesel.features)} must select "
            f"only {case.backend}"
        )

    for forbidden in _forbidden_packages(case):
        if packages_named(packages, forbidden):
            raise QualificationError(
                f"{case.name}: normal tree must not contain {forbidden}"
            )

    selected = {"diesel": diesel.version}
    if case.backend == "sqlite":
        sqlite = require_one(packages, "libsqlite3-sys", case)
        verify_sqlite(case, sqlite)
        selected["libsqlite3-sys"] = sqlite.version
    else:
        selected["pq-sys"] = require_one(packages, "pq-sys", case).version
    if case.is_async:
        selected.update(_verify_async_driver(case, packages))
    return selected

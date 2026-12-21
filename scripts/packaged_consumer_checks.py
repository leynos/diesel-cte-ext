"""Pure checks used by the packaged-consumer qualification gate.

The qualification gate packages ``diesel-cte-ext`` and builds fresh resolver-2
consumers from the resulting archive. This module holds the decisions that can
be tested without invoking Cargo: fixture definitions, normal-tree parsing and
assertions, manifest materialization, and archive inspection.
"""

from __future__ import annotations

import dataclasses
import re

MAX_LOG_BYTES = 256 * 1024
FORBIDDEN_BY_BACKEND = {
    "sqlite": (
        "diesel-async",
        "tokio",
        "tokio-postgres",
        "pq-sys",
        "postgres-protocol",
        "postgres-types",
    ),
    "postgres": ("diesel-async", "tokio", "tokio-postgres", "libsqlite3-sys"),
}


class QualificationError(Exception):
    """Indicate a failed package, graph, manifest, or runtime contract.

    Raises
    ------
    QualificationError
        A qualification assertion failed.
    """


@dataclasses.dataclass(frozen=True)
class CaseSpec:
    """Describe one consumer fixture.

    Parameters
    ----------
    name : str
        Fixture directory name.
    backend : str
        ``sqlite`` or ``postgres``.
    bundled : bool
        Whether SQLite uses bundled native sources.
    expected_test : str
        Test that must pass in the fixture.
    """

    name: str
    backend: str
    bundled: bool
    expected_test: str


CASES = (
    CaseSpec(
        "sqlite-baseline",
        "sqlite",
        False,
        "tests::recursive_sequence_returns_rows",
    ),
    CaseSpec(
        "sqlite-bundled",
        "sqlite",
        True,
        "tests::recursive_sequence_returns_rows",
    ),
    CaseSpec(
        "postgres-baseline",
        "postgres",
        False,
        "tests::builds_postgres_recursive_cte_sql",
    ),
)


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


def bounded(text: str, limit: int = MAX_LOG_BYTES) -> str:
    """Truncate UTF-8 text to a byte budget while retaining both ends.

    Parameters
    ----------
    text : str
        Diagnostic text.
    limit : int
        Maximum encoded byte count.

    Returns
    -------
    str
        Original text when it fits, otherwise head, marker and tail.
    """
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text
    marker = b"\n... [truncated] ...\n"
    if limit <= len(marker):
        return marker[:max(0, limit)].decode("ascii")
    budget = limit - len(marker)
    head = encoded[: budget // 8]
    tail = encoded[-(budget - budget // 8) :]
    return (head + marker + tail).decode("utf-8", errors="ignore")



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


def verify_tree(
    case: CaseSpec, packages: list[PackageVersion], expected_version: str
) -> dict[str, str]:
    """Check backend isolation and return selected native dependencies.

    The normal tree must contain Diesel 2.4.x and exactly the requested
    backend on the candidate. SQLite requires ``libsqlite3-sys >= 0.39``;
    bundled SQLite additionally requires 0.39.x with ``bundled`` enabled.
    Async and other-backend packages are forbidden.

    Parameters
    ----------
    case : CaseSpec
        Backend and SQLite expectations.
    packages : list[PackageVersion]
        Parsed ``cargo tree --edges normal`` entries.
    expected_version : str
        Candidate package version.

    Returns
    -------
    dict[str, str]
        Selected Diesel and native-driver versions.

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
    if cte.features != frozenset({case.backend}):
        raise QualificationError(
            f"{case.name}: diesel-cte-ext features {sorted(cte.features)} "
            f"must be exactly ['{case.backend}']"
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

    for forbidden in FORBIDDEN_BY_BACKEND[case.backend]:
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
    return selected

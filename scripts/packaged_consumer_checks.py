"""Pure checks used by the packaged-consumer qualification gate.

The qualification gate packages ``diesel-cte-ext`` and builds fresh resolver-2
consumers from the resulting archive. This module holds the decisions that can
be tested without invoking Cargo: fixture definitions, normal-tree parsing and
assertions, manifest materialization, and archive inspection.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import tarfile
import tomllib
from pathlib import Path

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
    """Raised when packaging, resolution, graph, or runtime checks fail."""


@dataclasses.dataclass(frozen=True)
class CaseSpec:
    """One fresh downstream consumer fixture."""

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
    """A package entry read from ``cargo tree --format '{p}|{f}'``."""

    name: str
    version: str
    features: frozenset[str]


def bounded(text: str, limit: int = MAX_LOG_BYTES) -> str:
    """Return *text*, keeping its head and tail when it exceeds *limit* bytes."""
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text
    head = encoded[: limit // 8].decode("utf-8", errors="replace")
    tail = encoded[-(limit - limit // 8) :].decode("utf-8", errors="replace")
    return f"{head}\n... [truncated {len(encoded) - limit} bytes] ...\n{tail}"


def parse_tree(output: str) -> list[PackageVersion]:
    """Parse ``cargo tree --format '{p}|{f}'`` output.

    Cargo repeats a package in the tree when it is reached through more than
    one parent, marking the later lines with ``(*)`` and listing only the
    features not yet shown. Entries with the same name and version are merged
    and their features unioned so each selected package appears once.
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
    """Return every selected occurrence of *name* in a parsed normal tree."""
    return [package for package in packages if package.name == name]


def version_tuple(version: str) -> tuple[int, ...]:
    """Parse the numeric prefix of a SemVer version into a comparison tuple."""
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
    """Return the single selected *name*, rejecting absence or ambiguity."""
    matches = packages_named(packages, name)
    if len(matches) != 1:
        found = [package.version for package in matches]
        raise QualificationError(
            f"{case.name}: expected one {name} package, found {found}"
        )
    return matches[0]


def verify_sqlite(case: CaseSpec, sqlite: PackageVersion) -> None:
    """Distinguish the system library from the reporter's bundled build."""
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
    """Assert the normal tree and return the selected package versions."""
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


def render_manifest(template: str, artifact_path: Path, version: str) -> str:
    """Point the fixture's exact dependency at the extracted candidate archive."""
    rendered, paths = re.subn(
        r'(^diesel-cte-ext\s*=\s*\{[^\n]*?path\s*=\s*")[^"]+(")',
        lambda match: f"{match.group(1)}{artifact_path.as_posix()}{match.group(2)}",
        template,
        count=1,
        flags=re.MULTILINE,
    )
    if paths != 1:
        raise QualificationError("fixture manifest has no diesel-cte-ext path")
    rendered, versions = re.subn(
        r'(^diesel-cte-ext\s*=\s*\{[^\n]*?version\s*=\s*")=[^"]+(")',
        lambda match: f"{match.group(1)}={version}{match.group(2)}",
        rendered,
        count=1,
        flags=re.MULTILINE,
    )
    if versions != 1:
        raise QualificationError("fixture manifest has no diesel-cte-ext version")
    return rendered


def archive_manifest(archive: Path, root: str) -> str:
    """Read the normalized manifest after checking fixture exclusions."""
    with tarfile.open(archive, "r:gz") as tar:
        names = tar.getnames()
        manifest_name = f"{root}/Cargo.toml"
        if manifest_name not in names:
            raise QualificationError(f"archive lacks {manifest_name}")
        for name in names:
            relative = name[len(root) + 1 :] if name.startswith(f"{root}/") else name
            if relative.startswith(("tests/feature_isolation/", "tests/packaged_consumer/")):
                raise QualificationError(f"archive contains test fixture {relative}")
        member = tar.getmember(manifest_name)
        extracted = tar.extractfile(member)
        if extracted is None:
            raise QualificationError(f"cannot read {manifest_name}")
        manifest_text = extracted.read().decode("utf-8")
        return manifest_text


def verify_dependencies(manifest: dict) -> None:
    """Check the packaged dependency lines and default backend pair."""
    dependencies = manifest.get("dependencies", {})
    if dependencies.get("diesel", {}).get("version") != "2.4":
        raise QualificationError("packaged manifest must require Diesel 2.4")
    if dependencies.get("diesel-async", {}).get("version") != "0.10":
        raise QualificationError("packaged manifest must require diesel-async 0.10")
    features = manifest.get("features", {})
    if features.get("default") != ["sqlite", "postgres"]:
        raise QualificationError("packaged manifest changed the default features")


def inspect_archive(
    archive: Path, expected_name: str, expected_version: str
) -> tuple[str, str]:
    """Validate the package manifest and exclusions; return manifest text and hash."""
    root = f"{expected_name}-{expected_version}"
    manifest_text = archive_manifest(archive, root)
    manifest = tomllib.loads(manifest_text)
    package = manifest.get("package", {})
    if package.get("name") != expected_name or package.get("version") != expected_version:
        raise QualificationError("packaged manifest has an unexpected identity")
    if package.get("rust-version") != "1.88":
        raise QualificationError("packaged manifest must declare rust-version 1.88")
    verify_dependencies(manifest)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    return manifest_text, digest

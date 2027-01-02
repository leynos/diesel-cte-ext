"""Unit tests for the packaged-consumer normal-tree verifier.

Exercise the accepted synchronous and asynchronous graphs and the dependency
leaks, version mismatches and missing async stacks each check must reject.
Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
# E402 keeps the uninstalled gate modules importable outside the checkout root.
sys.path.insert(0, str(SCRIPTS))

from packaged_consumer_checks import CASES, CaseSpec, QualificationError  # noqa: E402
from packaged_consumer_graphs import (  # noqa: E402
    PackageVersion,
    parse_tree,
    verify_tree,
)

SQLITE_CASE = CASES[0]
BUNDLED_CASE = CASES[1]
POSTGRES_CASE = CASES[2]
SQLITE_ASYNC_CASE = CASES[3]
POSTGRES_ASYNC_CASE = CASES[4]


def _tree(*packages: PackageVersion) -> list[PackageVersion]:
    """Return a package list from explicit entries."""
    return list(packages)


def _package(name: str, version: str, *features: str) -> PackageVersion:
    """Build one package entry."""
    return PackageVersion(name, version, frozenset(features))


def _sqlite_tree() -> list[PackageVersion]:
    """Return a valid fresh synchronous SQLite normal tree."""
    return _tree(
        _package("diesel-cte-ext", "0.4.0", "sqlite"),
        _package("diesel", "2.4.1", "sqlite", "std"),
        _package("libsqlite3-sys", "0.40.0", "pkg-config"),
    )


def _postgres_tree() -> list[PackageVersion]:
    """Return a valid fresh synchronous PostgreSQL normal tree."""
    return _tree(
        _package("diesel-cte-ext", "0.4.0", "postgres"),
        _package("diesel", "2.4.1", "postgres", "std"),
        _package("pq-sys", "0.7.10", "pkg-config"),
    )


def _sqlite_async_tree() -> list[PackageVersion]:
    """Return a valid fresh asynchronous SQLite normal tree."""
    return _tree(
        _package("diesel-cte-ext", "0.4.0", "sqlite", "async"),
        _package("diesel", "2.4.1", "sqlite", "std"),
        _package("libsqlite3-sys", "0.40.0", "pkg-config"),
        _package("diesel-async", "0.10.1", "sqlite", "tokio"),
        _package("tokio", "1.54.1", "macros", "rt"),
    )


def _postgres_async_tree() -> list[PackageVersion]:
    """Return a valid fresh asynchronous PostgreSQL normal tree."""
    return _tree(
        _package("diesel-cte-ext", "0.4.0", "postgres", "async"),
        _package("diesel", "2.4.1", "postgres", "std"),
        _package("pq-sys", "0.7.10", "pkg-config"),
        _package("diesel-async", "0.10.1", "postgres", "tokio"),
        _package("tokio", "1.54.1", "macros", "rt"),
        _package("tokio-postgres", "0.7.19", "runtime"),
    )


def test_tree_parser_reads_indentation_features_and_markers() -> None:
    """Tree glyphs, path suffixes, features, and repeated markers are parsed."""
    output = (
        "probe v0.0.0 (/tmp/probe)|\n"
        "├── diesel v2.4.1|__sqlite-shared,sqlite,std\n"
        "│   └── libsqlite3-sys v0.40.0|pkg-config (*)\n"
        "└── diesel-cte-ext v0.4.0 (/tmp/archive)|sqlite\n"
    )

    packages = parse_tree(output)

    assert [package.name for package in packages] == [
        "probe",
        "diesel",
        "libsqlite3-sys",
        "diesel-cte-ext",
    ], packages
    assert packages[2].features == frozenset({"pkg-config"}), packages[2]
    assert packages[3].version == "0.4.0", packages[3]



def test_tree_parser_merges_repeated_packages() -> None:
    """A package repeated by ``cargo tree`` is merged with unioned features."""
    output = (
        "app v0.0.0|\n"
        "├── diesel v2.4.1|__sqlite-shared,sqlite\n"
        "└── diesel-cte-ext v0.4.0|sqlite\n"
        "    └── diesel v2.4.1|std (*)\n"
    )

    packages = parse_tree(output)

    diesel = [package for package in packages if package.name == "diesel"]
    assert len(diesel) == 1, packages
    assert diesel[0].features == frozenset({"__sqlite-shared", "sqlite", "std"}), (
        diesel[0]
    )
    assert diesel[0].version == "2.4.1", diesel[0]



@pytest.mark.parametrize("case", [SQLITE_CASE, BUNDLED_CASE])
def test_sqlite_tree_accepts_baseline_and_bundled(case: CaseSpec) -> None:
    """A clean SQLite tree passes and reports the selected versions.

    Parameters
    ----------
    case : CaseSpec
        SQLite fixture definition to verify.
    """
    packages = _sqlite_tree()
    if case.bundled:
        packages[2] = _package("libsqlite3-sys", "0.39.0", "bundled")

    selected = verify_tree(case, packages, "0.4.0")

    assert selected["diesel"] == "2.4.1", selected
    expected_sqlite = "0.39.0" if case.bundled else "0.40.0"
    assert selected["libsqlite3-sys"] == expected_sqlite, selected


def test_sqlite_tree_rejects_optional_async_leak() -> None:
    """A synchronous tree must not contain diesel-async or Tokio."""
    packages = _sqlite_tree() + [_package("diesel-async", "0.10.1", "tokio")]

    with pytest.raises(QualificationError, match="diesel-async"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")


def test_sqlite_tree_rejects_postgres_native_client() -> None:
    """A synchronous SQLite tree must not contain pq-sys."""
    packages = _sqlite_tree() + [_package("pq-sys", "0.7.10", "pkg-config")]

    with pytest.raises(QualificationError, match="pq-sys"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")


def test_tree_rejects_diesel_before_2_4() -> None:
    """A Diesel 2.3 selection cannot satisfy the fresh Diesel 2.4 consumer."""
    packages = _sqlite_tree()
    packages[1] = _package("diesel", "2.3.14", "sqlite", "std")

    with pytest.raises(QualificationError, match="Diesel 2.4"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")


def test_tree_rejects_extra_backend_or_async_feature() -> None:
    """The packaged crate's selected features must be exactly the backend."""
    packages = _sqlite_tree()
    packages[0] = _package("diesel-cte-ext", "0.4.0", "sqlite", "async")

    with pytest.raises(QualificationError, match="features"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")


def test_tree_rejects_old_libsqlite3_sys() -> None:
    """The baseline must select libsqlite3-sys 0.39 or newer."""
    packages = _sqlite_tree()
    packages[2] = _package("libsqlite3-sys", "0.38.0", "pkg-config")

    with pytest.raises(QualificationError, match="below 0.39"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")


def test_bundled_requires_039_line_and_bundled_feature() -> None:
    """Bundled SQLite needs the 0.39 line and the bundled feature enabled."""
    wrong_line = _sqlite_tree()
    wrong_line[2] = _package("libsqlite3-sys", "0.40.0", "bundled")
    with pytest.raises(QualificationError, match="0.39.x"):
        verify_tree(BUNDLED_CASE, wrong_line, "0.4.0")

    no_bundled = _sqlite_tree()
    no_bundled[2] = _package("libsqlite3-sys", "0.39.0", "pkg-config")
    with pytest.raises(QualificationError, match="bundled"):
        verify_tree(BUNDLED_CASE, no_bundled, "0.4.0")


def test_postgres_tree_rejects_sqlite_and_accepts_pq_sys() -> None:
    """PostgreSQL selects pq-sys and must not pull libsqlite3-sys."""
    selected = verify_tree(POSTGRES_CASE, _postgres_tree(), "0.4.0")
    assert selected["pq-sys"] == "0.7.10", selected

    with_sqlite = _postgres_tree() + [_package("libsqlite3-sys", "0.40.0")]
    with pytest.raises(QualificationError, match="libsqlite3-sys"):
        verify_tree(POSTGRES_CASE, with_sqlite, "0.4.0")



def test_system_sqlite_rejects_accidental_bundling() -> None:
    """The system SQLite case must exercise a distinct native library setup."""
    packages = _sqlite_tree()
    packages[-1] = _package("libsqlite3-sys", "0.39.1", "bundled")
    with pytest.raises(QualificationError, match="system SQLite"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")



def test_ascii_tree_branches() -> None:
    """ASCII branches preserve nested and final dependencies."""
    packages = parse_tree("|-- diesel v2.4.1|sqlite\n|   `-- syn v2.0.0|derive")
    assert [entry.name for entry in packages] == ["diesel", "syn"], packages



@pytest.mark.parametrize(
    ("case", "features"),
    [(SQLITE_CASE, ("sqlite", "postgres")), (POSTGRES_CASE, ("postgres", "sqlite")),
     (SQLITE_CASE, ("std",)), (POSTGRES_CASE, ("std",))],
)
def test_wrong_diesel_backend(case: CaseSpec, features: tuple[str, ...]) -> None:
    """An isolated native tree cannot excuse incorrect Diesel features.

    Parameters
    ----------
    case : CaseSpec
        Fixture whose backend the Diesel features must match.
    features : tuple of str
        Diesel features to reject for the selected backend.
    """
    packages = _sqlite_tree() if case.backend == "sqlite" else _postgres_tree()
    packages[1] = _package("diesel", "2.4.1", *features)
    with pytest.raises(QualificationError, match="must select only"):
        verify_tree(case, packages, "0.4.0")


@pytest.mark.parametrize(
    ("case", "tree", "expected_features"),
    [
        (SQLITE_ASYNC_CASE, _sqlite_async_tree, {"async", "sqlite"}),
        (POSTGRES_ASYNC_CASE, _postgres_async_tree, {"async", "postgres"}),
    ],
)
def test_async_trees_accept_expected_async_stack(
    case: CaseSpec,
    tree: Callable[[], list[PackageVersion]],
    expected_features: set[str],
) -> None:
    """Async fixtures require the matching driver, runtime and backend.

    Parameters
    ----------
    case : CaseSpec
        Asynchronous fixture definition to verify.
    tree : callable
        Factory returning a valid asynchronous normal dependency tree.
    expected_features : set of str
        Exact extension features the fixture must select.
    """
    packages = tree()
    selected = verify_tree(case, packages, "0.4.0")

    assert selected["diesel"] == "2.4.1", selected
    assert selected["diesel-async"] == "0.10.1", selected
    assert selected["tokio"] == "1.54.1", selected
    assert packages[0].features == frozenset(expected_features), packages[0]


def test_async_trees_reject_missing_async_stack() -> None:
    """An async fixture must not qualify without diesel-async or Tokio."""
    packages = [
        package for package in _sqlite_async_tree() if package.name != "diesel-async"
    ]
    with pytest.raises(QualificationError, match="diesel-async"):
        verify_tree(SQLITE_ASYNC_CASE, packages, "0.4.0")
    packages = [package for package in _sqlite_async_tree() if package.name != "tokio"]
    with pytest.raises(QualificationError, match="tokio"):
        verify_tree(SQLITE_ASYNC_CASE, packages, "0.4.0")


def test_async_trees_reject_wrong_diesel_async_line_or_backend() -> None:
    """diesel-async must stay on 0.10.x and select only the requested backend."""
    old = _sqlite_async_tree()
    old[3] = _package("diesel-async", "0.9.1", "sqlite", "tokio")
    with pytest.raises(QualificationError, match="diesel-async 0.10"):
        verify_tree(SQLITE_ASYNC_CASE, old, "0.4.0")

    wrong_backend = _sqlite_async_tree()
    wrong_backend[3] = _package("diesel-async", "0.10.1", "postgres", "tokio")
    with pytest.raises(QualificationError, match="diesel-async features"):
        verify_tree(SQLITE_ASYNC_CASE, wrong_backend, "0.4.0")


def test_sync_trees_reject_async_stack() -> None:
    """A synchronous fixture must omit diesel-async, Tokio and tokio-postgres."""
    packages = _postgres_tree() + [_package("tokio-postgres", "0.7.19", "runtime")]
    with pytest.raises(QualificationError, match="tokio-postgres"):
        verify_tree(POSTGRES_CASE, packages, "0.4.0")
    packages = _sqlite_tree() + [_package("tokio", "1.54.1", "rt")]
    with pytest.raises(QualificationError, match="tokio"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")


def test_async_trees_reject_cross_backend_leak() -> None:
    """An async SQLite graph cannot contain PostgreSQL drivers."""
    packages = _sqlite_async_tree() + [_package("pq-sys", "0.7.10", "pkg-config")]
    with pytest.raises(QualificationError, match="pq-sys"):
        verify_tree(SQLITE_ASYNC_CASE, packages, "0.4.0")
    packages = _postgres_async_tree() + [
        _package("libsqlite3-sys", "0.40.0", "pkg-config")
    ]
    with pytest.raises(QualificationError, match="libsqlite3-sys"):
        verify_tree(POSTGRES_ASYNC_CASE, packages, "0.4.0")


def test_async_postgres_requires_tokio_postgres_driver() -> None:
    """Async PostgreSQL must carry its own driver, not just the async wrapper."""
    packages = [
        package
        for package in _postgres_async_tree()
        if package.name != "tokio-postgres"
    ]
    with pytest.raises(QualificationError, match="tokio-postgres"):
        verify_tree(POSTGRES_ASYNC_CASE, packages, "0.4.0")


def test_async_sqlite_requires_sqlite_async_backend_feature() -> None:
    """An async driver without the selected backend feature is not sufficient."""
    packages = _sqlite_async_tree()
    packages[3] = _package("diesel-async", "0.10.1", "tokio")
    with pytest.raises(QualificationError, match="diesel-async features"):
        verify_tree(SQLITE_ASYNC_CASE, packages, "0.4.0")


def test_extension_feature_set_exact_for_async_and_sync() -> None:
    """Extension features must match each fixture exactly."""
    packages = _sqlite_async_tree()
    packages[0] = _package("diesel-cte-ext", "0.4.0", "sqlite")
    with pytest.raises(QualificationError, match="must be exactly"):
        verify_tree(SQLITE_ASYNC_CASE, packages, "0.4.0")
    packages = _sqlite_tree()
    packages[0] = _package("diesel-cte-ext", "0.4.0", "sqlite", "async")
    with pytest.raises(QualificationError, match="must be exactly"):
        verify_tree(SQLITE_CASE, packages, "0.4.0")




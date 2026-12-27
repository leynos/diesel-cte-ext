"""Unit tests for the packaged-consumer qualification checks.

The checks parse Cargo's normal tree, reject dependency leaks and version
mismatches, rewrite fixture manifests, and inspect the packaged archive. These
tests exercise both accepted inputs and the plausible incorrect outputs each
check must reject, without invoking Cargo.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import hashlib
import io
import sys
import tarfile
import tomllib
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
# E402 is necessary because the uninstalled gate modules live outside the test path.
sys.path.insert(0, str(SCRIPTS))

from packaged_consumer_archive import inspect_archive, render_manifest  # noqa: E402
from packaged_consumer_checks import (  # noqa: E402
    CASES,
    CaseSpec,
    PackageVersion,
    QualificationError,
    bounded,
    parse_tree,
    verify_tree,
)

from test_packaged_consumer import cargo_command  # noqa: E402

SQLITE_CASE = CASES[0]
BUNDLED_CASE = CASES[1]
POSTGRES_CASE = CASES[2]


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


def _archive(tmp_path: Path, manifest: str, *extra: str) -> Path:
    """Create a minimal ``.crate`` archive with a normalized manifest."""
    path = tmp_path / "diesel-cte-ext-0.4.0.crate"
    with tarfile.open(path, "w:gz") as tar:
        payload = manifest.encode("utf-8")
        info = tarfile.TarInfo("diesel-cte-ext-0.4.0/Cargo.toml")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
        for member in extra:
            empty = tarfile.TarInfo(member)
            empty.size = 0
            tar.addfile(empty, io.BytesIO())
    return path


def _manifest() -> str:
    """Return a valid normalized packaged manifest."""
    return (
        '[package]\nname = "diesel-cte-ext"\nversion = "0.4.0"\n'
        'rust-version = "1.88"\n'
        '[dependencies.diesel]\nversion = "2.4"\n'
        '[dependencies.diesel-async]\nversion = "0.10"\noptional = true\n'
        '[features]\ndefault = ["sqlite", "postgres"]\n'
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
    """A clean SQLite tree passes and reports the selected versions."""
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


def test_render_manifest_rewrites_path_and_exact_version() -> None:
    """The fixture's dependency points at the extracted archive and version."""
    template = (
        "[dependencies]\n"
        'diesel-cte-ext = { version = "=0.3.0", path = "../../..", '
        'features = ["sqlite"] }\n'
    )

    rendered = render_manifest(template, Path("/tmp/archive"), "0.4.0")

    assert 'version = "=0.4.0"' in rendered, rendered
    assert 'path = "/tmp/archive"' in rendered, rendered


def test_render_manifest_rejects_a_missing_dependency() -> None:
    """A template without the package dependency cannot be materialized."""
    with pytest.raises(QualificationError, match="diesel-cte-ext"):
        render_manifest("[dependencies]\ndiesel = \"2.4\"\n", Path("/tmp/a"), "0.4.0")


def test_inspect_archive_returns_hash_and_manifest(tmp_path: Path) -> None:
    """A clean candidate archive exposes its normalized manifest and digest."""
    archive = _archive(tmp_path, _manifest())

    manifest, digest = inspect_archive(archive, "diesel-cte-ext", "0.4.0")

    assert "rust-version = \"1.88\"" in manifest, manifest
    assert digest == hashlib.sha256(archive.read_bytes()).hexdigest(), digest


def test_inspect_archive_rejects_leaked_fixtures(tmp_path: Path) -> None:
    """Fixture directories must not enter the published archive."""
    archive = _archive(
        tmp_path,
        _manifest(),
        "diesel-cte-ext-0.4.0/tests/packaged_consumer/sqlite-baseline/src/lib.rs",
    )

    with pytest.raises(QualificationError, match="test fixture"):
        inspect_archive(archive, "diesel-cte-ext", "0.4.0")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('rust-version = "1.88"', 'rust-version = "1.86"', "rust-version"),
        ('version = "2.4"', 'version = "2"', "Diesel 2.4"),
        ('version = "0.10"', 'version = "0.9"', "diesel-async 0.10"),
        ('default = ["sqlite", "postgres"]', 'default = ["sqlite"]', "default"),
    ],
)
def test_inspect_archive_rejects_contract_changes(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    """The packaged manifest keeps its MSRV, dependency line, and defaults."""
    archive = _archive(tmp_path, _manifest().replace(old, new, 1))

    with pytest.raises(QualificationError, match=message):
        inspect_archive(archive, "diesel-cte-ext", "0.4.0")


def test_bounded_keeps_head_and_tail() -> None:
    """Oversized diagnostics are truncated with a marker preserving both ends."""
    result = bounded("a" * 100 + "b" * 100, limit=64)

    assert len(result.encode()) == 64, result
    assert "truncated" in result, result
    assert result.startswith("a"), result
    assert result.endswith("b"), result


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


def test_relative_cargo_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A spaced launcher path remains usable from the extracted consumer."""
    monkeypatch.chdir(tmp_path)
    launcher = tmp_path / "custom cargo"
    launcher.touch()
    assert cargo_command(launcher.name) == [str(launcher)], (
        "spaced launcher must become absolute"
    )
    assert cargo_command("'custom cargo' +stable") == [str(launcher), "+stable"], (
        "quoted launcher must preserve the toolchain argument"
    )


@pytest.mark.parametrize("directory", ["ordinary", 'quote"here', r"back\slash", "emoji-🚀"])
def test_candidate_path_round_trip(directory: str) -> None:
    """The rendered dependency must preserve the exact extracted path."""
    path = Path("/tmp") / directory
    template = '[dependencies]\ndiesel-cte-ext = { version = "=0.3.0", path = ".." }'
    dependency = tomllib.loads(render_manifest(template, path, "0.4.0"))["dependencies"]
    assert dependency["diesel-cte-ext"] == {
        "path": path.as_posix(), "version": "=0.4.0"
    }, dependency


@pytest.mark.parametrize(
    ("case", "features"),
    [(SQLITE_CASE, ("sqlite", "postgres")), (POSTGRES_CASE, ("postgres", "sqlite")),
     (SQLITE_CASE, ("std",)), (POSTGRES_CASE, ("std",))],
)
def test_wrong_diesel_backend(case: CaseSpec, features: tuple[str, ...]) -> None:
    """An isolated native tree cannot excuse incorrect Diesel features."""
    packages = _sqlite_tree() if case.backend == "sqlite" else _postgres_tree()
    packages[1] = _package("diesel", "2.4.1", *features)
    with pytest.raises(QualificationError, match="must select only"):
        verify_tree(case, packages, "0.4.0")


def test_package_outputs_are_private(tmp_path: Path) -> None:
    """A second package operation must leave the first archive intact."""
    from packaged_consumer_runner import CargoRunner, package_candidate
    from test_packaged_consumer import _package_target, _publish_archive

    (tmp_path / "Cargo.toml").write_text(_manifest())
    template = _archive(tmp_path, _manifest())

    fake = tmp_path / "package.py"
    fake.write_text("""import os, shutil, sys
from pathlib import Path

assert sys.argv[2] == "package", sys.argv
template = Path(sys.argv[1])
output = Path(os.environ["CARGO_TARGET_DIR"]) / "package"
output.mkdir(parents=True, exist_ok=True)
shutil.copy2(template, output / template.name)
""")
    command = [sys.executable, str(fake), str(template)]
    runner = CargoRunner(command, tmp_path, {})
    first = package_candidate(runner, tmp_path, _package_target(tmp_path))
    second = package_candidate(runner, tmp_path, _package_target(tmp_path))
    _publish_archive(tmp_path, first.manifest, first.digest)
    assert first.archive != second.archive, "each run needs a private archive"
    assert hashlib.sha256(first.archive.read_bytes()).hexdigest() == first.digest, first
    assert (tmp_path / "package-sha256.txt").read_text().strip() == first.digest, first
    assert (tmp_path / "archive-manifest.toml").read_text() == _manifest(), first
    with pytest.raises(QualificationError, match="refusing to reuse"):
        package_candidate(runner, tmp_path, first.archive.parents[1])

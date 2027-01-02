"""Check the pure qualification rules in packaged_consumer_checks.

Round-trip packaged_consumer_archive paths through the TOML parser.
Generate Unicode diagnostics, version numbers and Cargo tree records with
Hypothesis to exercise byte limits, numeric ordering and feature aggregation."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

from hypothesis import example, given, strategies as st

# These scripts are executable helpers rather than an installed Python package.
# Add their directory before importing the same pure checks used by the gate.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from packaged_consumer_archive import render_manifest  # noqa: E402
from packaged_consumer_checks import bounded  # noqa: E402
from packaged_consumer_graphs import parse_tree, version_tuple  # noqa: E402

TRUNCATION_MARKER = "\n... [truncated] ...\n"
UNICODE_TEXT = st.text().filter(lambda value: TRUNCATION_MARKER not in value)
SEMVER_TRIPLE = st.tuples(*(st.integers(min_value=0, max_value=9999) for _ in range(3)))
TREE_PREFIX = st.sampled_from(["", "├── ", "│   └── ", "|-- ", "|   `-- "])
TREE_RECORD = st.tuples(
    st.sampled_from(["alpha", "beta", "gamma", "delta"]),
    st.sets(st.sampled_from(["sqlite", "postgres", "std", "derive"])),
    TREE_PREFIX,
)


@given(text=UNICODE_TEXT, limit=st.integers(min_value=0, max_value=1024))
def test_bounded_preserves_text_or_both_ends_within_byte_budget(text: str, limit: int) -> None:
    """The complete diagnostic, including its marker, respects the byte cap."""
    result = bounded(text, limit)
    assert len(result.encode()) <= limit, "diagnostic and marker must fit the byte budget"
    if len(text.encode()) <= limit:
        assert result == text, "text that fits must remain unchanged"
    elif limit <= len(TRUNCATION_MARKER):
        assert result == TRUNCATION_MARKER[:limit], "tiny budgets retain a bounded marker"
    else:
        head, marker, tail = result.partition(TRUNCATION_MARKER)
        assert marker, "truncated diagnostics must identify truncation"
        assert text.startswith(head), "diagnostic head must be an input prefix"
        assert text.endswith(tail), "diagnostic tail must be an input suffix"
        if limit >= len(TRUNCATION_MARKER) + 32:
            assert head and tail, "sufficient budgets must retain content at both ends"


@given(first=SEMVER_TRIPLE, second=SEMVER_TRIPLE)
def test_numeric_versions_preserve_tuple_order(
    first: tuple[int, int, int], second: tuple[int, int, int]
) -> None:
    """Numeric version comparison must agree with integer tuple comparison."""
    first_version = version_tuple(".".join(map(str, first)))
    second_version = version_tuple(".".join(map(str, second)))
    assert (first_version < second_version) == (first < second), "version order must be numeric"
    assert (first_version == second_version) == (first == second), "version equality must agree"


@given(records=st.lists(TREE_RECORD, min_size=1, max_size=30))
def test_tree_merges_duplicate_features_in_first_appearance_order(
    records: list[tuple[str, set[str], str]],
) -> None:
    """Unicode and ASCII tree branches preserve identity and feature unions."""
    records = [*records, (records[0][0], {"extra"}, "|   `-- ")]
    lines = [
        f"{prefix}{name} v2.4.1|{','.join(sorted(features))} (*)"
        for name, features, prefix in records
    ]
    packages = parse_tree("\n".join(lines))
    expected_names = list(dict.fromkeys(name for name, _, _ in records))
    assert [package.name for package in packages] == expected_names, (
        "each package must appear once in its first appearance order"
    )
    for package in packages:
        expected_features = set().union(
            *(features for name, features, _ in records if name == package.name)
        )
        assert package.features == expected_features, "duplicate features must be unioned"


@given(text=st.text(alphabet=st.characters(codec="utf-8", exclude_characters="\0")))
@example(text='quote"back\\slash\n\x01\x7f🚀')
def test_rendered_path_preserves_unicode_and_version(text: str) -> None:
    """TOML escaping must preserve every UTF-8 path and the exact candidate pin."""
    path = Path("/tmp", text)
    template = '[dependencies]\ndiesel-cte-ext = { version = "=0.3.0", path = ".." }'
    manifest = tomllib.loads(render_manifest(template, path, "0.4.0"))
    dependency = manifest["dependencies"]["diesel-cte-ext"]
    assert dependency["path"] == path.as_posix(), "the extracted path must round-trip"
    assert dependency["version"] == "=0.4.0", "the package pin must stay exact"

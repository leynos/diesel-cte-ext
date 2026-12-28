"""Model candidate identity and Lading summaries independently of their validators.

The version model specifies the accepted lexical grammar, including optional
prerelease text. Empty tags intentionally represent untagged PR rehearsals.
"""

import importlib.util
import json
import re
import string
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from hypothesis import example, given
from hypothesis import strategies as st
from hypothesis.strategies import DrawFn

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "release_properties_candidate", ROOT / "scripts/release/release_candidate.py"
)
release = importlib.util.module_from_spec(SPEC)
sys.path.insert(0, str(ROOT / "scripts/release"))
try:
    SPEC.loader.exec_module(release)
finally:
    sys.path.pop(0)

CRATE = "diesel-cte-ext"
HEX = string.digits + "abcdef"
SUFFIX_ALPHABET = string.ascii_letters + string.digits + ".-"
DECIMAL = st.text(string.digits, min_size=1, max_size=8)
CORE = st.tuples(DECIMAL, DECIMAL, DECIMAL).map(".".join)
SUFFIX = st.text(SUFFIX_ALPHABET, min_size=1, max_size=15)
VALID_VERSION = st.one_of(
    CORE, st.tuples(CORE, SUFFIX).map(lambda pair: "-".join(pair))
)
VERSIONS = st.one_of(VALID_VERSION, st.text(max_size=45))
COMMITS = st.one_of(st.text(HEX, min_size=40, max_size=40), st.text(max_size=65))
DIGESTS = st.one_of(st.text(HEX, min_size=64, max_size=64), st.text(max_size=75))
ACCEPTED_OUTCOMES = (
    "verified (dry-run publish archive matches)",
    "already published and identical (skipping cargo publish)",
)
ORDINARY_LINE = r"(?!Archive checks against )[^\n]*\n"
SECTION_BOUNDARY = r"(?!Archive checks against |- )[^\n]*\n"
REPORT_NOISE = st.sampled_from(
    ["", "other section", "- unrelated row", "Finished rehearsal"]
)


def _version_in_language(value: str) -> bool:
    """Recognize three ASCII decimal components and optional nonempty suffix text."""
    core, separator, suffix = value.partition("-")
    components = core.split(".")
    valid_core = len(components) == 3 and all(
        _ascii_decimal(part) for part in components
    )
    valid_suffix = (
        not separator or bool(suffix) and set(suffix).issubset(SUFFIX_ALPHABET)
    )
    return valid_core and valid_suffix


def _ascii_decimal(value: str) -> bool:
    """Reject Unicode digits and empty components without using the production regex."""
    return bool(value) and set(value).issubset(string.digits)


def _lowercase_hex(value: str, length: int) -> bool:
    """Model a fixed-length lowercase hexadecimal field using its alphabet."""
    return len(value) == length and set(value).issubset(HEX)


def candidate(
    version: str, tag: str, commit: str = "a" * 40, digest: str = "b" * 64
) -> dict[str, str]:
    """Build a complete record while allowing independently generated identity fields.

    Parameters
    ----------
    version : str
        Crate version under test.
    tag : str
        Release tag or empty rehearsal tag.
    commit : str
        Proposed Git revision.
    digest : str
        Proposed archive SHA-256.

    Returns
    -------
    dict[str, str]
        Serializable identity fields.
    """
    return {
        "name": CRATE,
        "version": version,
        "tag": tag,
        "commit": commit,
        "sha256": digest,
    }


def read_record(record: dict[str, str]) -> dict[str, str]:
    """Exercise the real JSON reader with a fresh file for each generated example.

    Parameters
    ----------
    record : dict[str, str]
        Proposed candidate identity.

    Returns
    -------
    dict[str, str]
        Validated identity read from disk.

    Raises
    ------
    ValueError
        If any candidate field is invalid.
    """
    with TemporaryDirectory(prefix="candidate-property-") as directory:
        path = Path(directory) / "candidate.json"
        path.write_text(json.dumps(record))
        return release.read_candidate(path)


def _accepted_record(record: dict[str, str]) -> bool:
    """Observe acceptance through the production reader's public validation boundary."""
    try:
        assert read_record(record) == record, "accepted identity must remain unchanged"
    except ValueError:
        return False
    return True


def identity_in_language(record: dict[str, str]) -> bool:
    """Combine independently specified version, tag and fixed hexadecimal contracts.

    Parameters
    ----------
    record : dict[str, str]
        Proposed candidate identity.

    Returns
    -------
    bool
        Whether the model admits the record.
    """
    return all(
        (
            _version_in_language(record["version"]),
            record["tag"] in ("", "v" + record["version"]),
            _lowercase_hex(record["commit"], 40),
            _lowercase_hex(record["sha256"], 64),
        )
    )


@given(version=VERSIONS, tag=st.text(max_size=50), commit=COMMITS, digest=DIGESTS)
@example(version="0.4.0-beta1", tag="v0.4.0-beta1", commit="a" * 40, digest="b" * 64)
@example(version="١.2.3", tag="v١.2.3", commit="a" * 40, digest="b" * 64)
@example(version="../bad", tag="", commit="a" * 40, digest="b" * 64)
@example(version="0.4.0-beta1", tag="v0.3.0", commit="a" * 40, digest="b" * 64)
@example(version="0.4.0-beta1", tag="", commit="../bad", digest="b" * 64)
@example(version="0.4.0-beta1", tag="", commit="a" * 40, digest="bad")
def test_candidate_acceptance_matches_independent_identity_language(
    version: str, tag: str, commit: str, digest: str
) -> None:
    """Arbitrary strings cannot pass unless every independent identity premise holds.

    Parameters
    ----------
    version : str
        Crate version under test.
    tag : str
        Release tag or empty rehearsal tag.
    commit : str
        Proposed Git revision.
    digest : str
        Proposed archive SHA-256.
    """
    record = candidate(version, tag, commit, digest)
    assert _accepted_record(record) == identity_in_language(record), (
        "candidate admission must match the identity model"
    )


@given(version=VERSIONS, tagged=st.booleans())
@example(version="1.2.3-", tagged=True)
@example(version="1.2.3+build", tagged=True)
@example(version="01.002.0003-beta.1", tagged=False)
def test_version_language_is_decisive_when_other_identity_fields_are_valid(
    version: str, tagged: bool
) -> None:
    """Matching tags isolate lexical version validation across valid and invalid strings.

    Parameters
    ----------
    version : str
        Crate version under test.
    tagged : bool
        Whether the candidate comes from a tag.
    """
    tag = "v" + version if tagged else ""
    record = candidate(version, tag)
    assert _accepted_record(record) == _version_in_language(version), (
        "matching tags must admit exactly the specified version language"
    )


@given(version=VALID_VERSION, tagged=st.booleans())
def test_valid_versions_accept_only_matching_or_rehearsal_tags(
    version: str, tagged: bool
) -> None:
    """Constructive valid inputs keep version properties from passing only on rejection.

    Parameters
    ----------
    version : str
        Crate version under test.
    tagged : bool
        Whether the candidate comes from a tag.
    """
    tag = "v" + version if tagged else ""
    record = candidate(version, tag)
    assert _version_in_language(version), (
        "generated versions must belong to the independently defined language"
    )
    assert read_record(record) == record, (
        "valid release and rehearsal identities must be admitted"
    )
    assert not _accepted_record(candidate(version, tag + "!")), (
        "a mismatching tag must always be refused"
    )


def report_in_language(version: str, report: str) -> bool:
    """Describe a single archive summary as a regular section grammar.

    Parameters
    ----------
    version : str
        Crate version under test.
    report : str
        Complete rehearsal transcript.

    Returns
    -------
    bool
        Whether the transcript has exactly one qualifying summary.
    """
    outcomes = "|".join(map(re.escape, ACCEPTED_OUTCOMES))
    row = re.escape(f"- {CRATE} {version}: ") + rf"(?:{outcomes})\n"
    header = r"Archive checks against [^\n]*\n"
    grammar = (
        rf"(?:{ORDINARY_LINE})*{header}{row}(?:{SECTION_BOUNDARY}(?:{ORDINARY_LINE})*)?"
    )
    normalized = "".join(line + "\n" for line in report.splitlines())
    return re.fullmatch(grammar, normalized) is not None


def _accepted_report(version: str, report: str) -> bool:
    """Observe rehearsal validation without invoking Lading, Cargo or the network."""
    try:
        release.rehearsal(candidate(version, ""), report)
    except ValueError:
        return False
    return True


@st.composite
def report_cases(draw: DrawFn) -> tuple[str, str]:
    """Generate ordering, duplication and identity variations in archive summaries.

    Parameters
    ----------
    draw : DrawFn
        Generator provided by Hypothesis.

    Returns
    -------
    tuple[str, str]
        Candidate version and a potentially malformed transcript.
    """
    version = draw(VALID_VERSION)
    rows = [f"- {CRATE} {version}: {outcome}" for outcome in ACCEPTED_OUTCOMES]
    foreign_rows = st.tuples(
        st.sampled_from([CRATE, "other"]),
        VERSIONS,
        st.sampled_from([*ACCEPTED_OUTCOMES, "failed", "not verified"]),
    ).map(lambda fields: f"- {fields[0]} {fields[1]}: {fields[2]}")
    lines = draw(
        st.lists(
            st.one_of(
                REPORT_NOISE,
                foreign_rows,
                st.sampled_from(
                    rows
                    + [
                        "Archive checks against crates.io",
                        "- other 1.0.0: verified",
                        f"- {CRATE} {version}: failed",
                    ]
                ),
            ),
            max_size=16,
        )
    )
    return version, "\n".join(lines)


@given(case=report_cases())
@example(
    case=(
        "0.4.0-beta1",
        "Archive checks against crates.io\n- diesel-cte-ext 0.4.0-beta1: verified (dry-run publish archive matches)",
    )
)
def test_lading_reports_match_independent_section_grammar(
    case: tuple[str, str],
) -> None:
    """Missing, duplicate, foreign and failed rows must follow the section contract.

    Parameters
    ----------
    case : tuple[str, str]
        Expected version and generated Lading output.
    """
    version, report = case
    assert _accepted_report(version, report) == report_in_language(version, report), (
        "archive summary acceptance must match its grammar"
    )


@given(
    version=VALID_VERSION,
    outcome=st.sampled_from(ACCEPTED_OUTCOMES),
    noise=st.lists(REPORT_NOISE, max_size=8),
)
def test_valid_lading_reports_preserve_candidate_identity(
    version: str, outcome: str, noise: list[str]
) -> None:
    """Both accepted outcomes remain valid amid unrelated report sections.

    Parameters
    ----------
    version : str
        Crate version under test.
    outcome : str
        Successful archive check result.
    noise : list[str]
        Lines outside the archive section.
    """
    row = f"- {CRATE} {version}: {outcome}"
    report = "\n".join([*noise, "Archive checks against crates.io", row, "", *noise])
    assert report_in_language(version, report), (
        "constructive archive reports must satisfy the independent grammar"
    )
    assert _accepted_report(version, report), "verified candidate archive must qualify"
    duplicate = f"Archive checks against crates.io\n{row}\n{row}"
    assert not _accepted_report(version, duplicate), (
        "duplicate archive outcomes must never qualify"
    )

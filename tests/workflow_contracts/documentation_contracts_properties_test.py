"""Check Markdown fence recognition against an independent regular grammar.

The oracle describes complete documents as ordinary lines interleaved with
marked blocks. It does not use the production scanner, marker regex or state.
These properties complement documentation_contracts_test with generated marker,
fence and body orderings. They compare loader.parse with a complete-document
grammar and check source diagnostics without invoking the CLI or Cargo.
"""

import re
import string
import sys
from pathlib import Path

from hypothesis import example, given
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from documentation_contracts.loader import parse

ExampleRecord = tuple[str, str, str, str, int]
Outcome = tuple[str, list[ExampleRecord] | None]
BlockInput = tuple[str, str, list[str], int]

PATH = "generated.md"
SAFE_LINE = r"(?![^\n]*(?:```|~~~|tested-example))[^\n]*\n"
# A document is ordinary lines interleaved with marked blocks. Blank gaps
# belong between a marker and its opening fence, never between body fragments.
BLOCK = (
    r"<!-- tested-example: (?P<identifier>[a-z][a-z0-9]*(?:-[a-z0-9]+)*) -->\n"
    r"(?:[^\S\n]*\n)*```(?P<language>rust,no_run|rust|toml|bash)\n"
    + rf"(?P<body>(?:{SAFE_LINE})*)```\n"
)
DOCUMENT = re.compile(rf"(?:{SAFE_LINE})*(?:{BLOCK}(?:{SAFE_LINE})*)*")
EXAMPLES = re.compile(BLOCK)
LETTERS = string.ascii_lowercase
IDENTIFIERS = st.builds(
    lambda initial, tail, segments: (
        initial + tail + "".join("-" + part for part in segments)
    ),
    st.sampled_from(LETTERS),
    st.text(LETTERS + string.digits, max_size=10),
    st.lists(st.text(LETTERS + string.digits, min_size=1, max_size=8), max_size=3),
)
LANGUAGES = st.sampled_from(["rust", "rust,no_run", "toml", "bash"])
BODY_LINES = st.text(
    string.ascii_letters + string.digits + string.punctuation + " \tλé", max_size=30
)
MARKERS = IDENTIFIERS.map(lambda identifier: f"<!-- tested-example: {identifier} -->")
INVALID_MARKERS = st.tuples(st.sampled_from(["A", "1", "_", "λ"]), IDENTIFIERS).map(
    lambda pair: f"<!-- tested-example: {pair[0]}{pair[1]} -->"
)
UNSUPPORTED_FENCES = (
    st.text(LETTERS, min_size=1, max_size=12)
    .filter(lambda language: language not in ("rust", "toml", "bash"))
    .map(lambda language: "```" + language)
)
SPECIAL_LINES = st.sampled_from(
    [
        "",
        " \t",
        "```",
        "```python",
        "```rust,ignore",
        "~~~rust",
        " ```rust",
        "> ```rust",
        "<!-- tested-example: BAD -->",
        "<!-- tested-example: -->",
        "text tested-example text",
        "body ``` nested",
        "body ~~~ nested",
    ]
)
LINES = st.one_of(
    BODY_LINES,
    MARKERS,
    INVALID_MARKERS,
    UNSUPPORTED_FENCES,
    LANGUAGES.map(lambda language: "```" + language),
    SPECIAL_LINES,
)
BLOCK_INPUTS = st.tuples(
    IDENTIFIERS,
    LANGUAGES,
    st.lists(
        BODY_LINES.filter(
            lambda line: (
                not any(token in line for token in ("```", "~~~", "tested-example"))
            )
        ),
        max_size=6,
    ),
    st.integers(0, 3),
)


def grammar_outcome(text: str) -> Outcome:
    """Recognize the complete regular grammar and derive exact source records.

    Parameters
    ----------
    text : str
        Complete Markdown document, with its original logical line order.

    Returns
    -------
    Outcome
        Acceptance with exact expected source records, or rejection without records.
    """
    normalized = "".join(line + "\n" for line in text.splitlines())
    if not DOCUMENT.fullmatch(normalized):
        return "rejected", None
    examples = [
        (
            match["identifier"],
            match["language"],
            match["body"] or "\n",
            PATH,
            normalized.count("\n", 0, match.start("language")) + 1,
        )
        for match in EXAMPLES.finditer(normalized)
    ]
    return "accepted", examples


def parser_outcome(text: str) -> Outcome:
    """Capture accepted records or require a bounded, source-located refusal.

    Parameters
    ----------
    text : str
        Complete Markdown document, with its original logical line order.

    Returns
    -------
    Outcome
        Observed parser acceptance or a refusal with verified source diagnostics.
    """
    try:
        examples = parse(text, PATH)
    except ValueError as error:
        match = re.fullmatch(r"generated\.md:([1-9][0-9]*): .+", str(error))
        assert match, f"rejection must identify document, line and reason: {error}"
        assert int(match[1]) <= len(text.splitlines()), (
            "diagnostic must name a source line"
        )
        return "rejected", None
    return "accepted", [
        (item.identifier, item.language, item.body, item.path, item.line)
        for item in examples
    ]


def render_block(record: BlockInput) -> str:
    """Construct a valid marked block from independently generated components.

    Parameters
    ----------
    record : BlockInput
        Identifier, language, safe body lines and marker-gap size.

    Returns
    -------
    str
        Complete marked block with a final newline.
    """
    identifier, language, body, blanks = record
    lines = [
        f"<!-- tested-example: {identifier} -->",
        *([""] * blanks),
        "```" + language,
        *body,
        "```",
    ]
    return "\n".join(lines) + "\n"


@given(
    lines=st.lists(LINES, max_size=35), newline=st.sampled_from(["\n", "\r\n", "\r"])
)
@example(
    lines=["<!-- tested-example: first -->", "<!-- tested-example: second -->"],
    newline="\n",
)
@example(
    lines=[
        "<!-- tested-example: first -->",
        "```rust",
        "<!-- tested-example: nested -->",
        "```",
    ],
    newline="\n",
)
@example(
    lines=["<!-- tested-example: first -->", "```python", "print(1)", "```"],
    newline="\n",
)
def test_line_sequences_match_independent_fence_grammar(
    lines: list[str], newline: str
) -> None:
    """All line orderings either preserve recognized blocks or fail with a location.

    Parameters
    ----------
    lines : list[str]
        Generated marker, fence, blank, body and ordinary text lines.
    newline : str
        Logical line separator used to encode the generated document.
    """
    text = newline.join(lines) + newline
    assert parser_outcome(text) == grammar_outcome(text), (
        "scanner must agree with the document grammar"
    )


@given(records=st.lists(BLOCK_INPUTS, min_size=1, max_size=8))
def test_generated_supported_blocks_preserve_identifiers_and_bodies(
    records: list[BlockInput],
) -> None:
    """Valid documents exercise every supported language and arbitrary body content.

    Parameters
    ----------
    records : list[BlockInput]
        Constructively generated supported blocks.
    """
    text = "ordinary prose\n" + "ordinary prose\n".join(map(render_block, records))
    expected = grammar_outcome(text)
    assert expected[0] == "accepted", (
        "constructive grammar must generate accepted documents"
    )
    assert parser_outcome(text) == expected, (
        "all identifiers, bodies and opening locations must survive"
    )

"""Load every maintained fence with strict, source-located marker validation.

The documentation gate uses this parser to load examples directly from README.md
and the maintained guides. It validates marker and fence structure, retains
source locations and rejects duplicate identifiers across the document set.
The entrypoint in scripts/test_documentation_contracts.py composes its Example
records with registry dispositions and semantic validation.
"""

import re
from dataclasses import dataclass
from pathlib import Path

DOCUMENTS: tuple[str, ...] = (
    "README.md",
    "docs/users-guide.md",
    "docs/v0-4-0-migration-guide.md",
)
MARKER: re.Pattern[str] = re.compile(
    r"<!-- tested-example: ([a-z][a-z0-9]*(?:-[a-z0-9]+)*) -->"
)


@dataclass(frozen=True)
class Example:
    """One example retains its source for actionable diagnostics.

    Attributes
    ----------
    identifier : str
        Stable identifier claimed by the maintained marker.
    language : str
        Exact supported fence language, including any no_run attribute.
    body : str
        Source body with normalized newlines and a trailing newline.
    path : str
        Document label used in diagnostics.
    line : int
        One-based location of the opening fence.
    """

    identifier: str
    language: str
    body: str
    path: str
    line: int

    def fail(self, reason: str) -> ValueError:
        """Describe a failed semantic contract at its maintained source.

        Parameters
        ----------
        reason : str
            Failed expectation to include in the source-located diagnostic.

        Returns
        -------
        ValueError
            Exception containing the example identifier, source location and reason.
        """
        return ValueError(f"{self.path}:{self.line}: {self.identifier}: {reason}")


def diagnostic(path: str, number: int, reason: str) -> ValueError:
    """Attach a document location to a parser failure.

    Parameters
    ----------
    path : str
        Document label retained in examples and diagnostics.
    number : int
        One-based source line number for a diagnostic.
    reason : str
        Failed expectation to include in the source-located diagnostic.

    Returns
    -------
    ValueError
        Exception containing the document, one-based line number and reason.
    """
    return ValueError(f"{path}:{number}: {reason}")


def contains_fence(line: str) -> bool:
    """Recognize fence-like text, including unsupported Markdown containers.

    Parameters
    ----------
    line : str
        Logical source line without its line terminator.

    Returns
    -------
    bool
        Whether the line contains a supported or unsupported fence-like token.
    """
    return re.search(r"```|~~~", line) is not None


def marker_identifier(line: str, pending: str | None, path: str, number: int) -> str:
    """Read a marker while rejecting invalid syntax and consecutive markers.

    Parameters
    ----------
    line : str
        Logical source line without its line terminator.
    pending : str | None
        Identifier awaiting an opening fence, or None outside a marked block.
    path : str
        Document label retained in examples and diagnostics.
    number : int
        One-based source line number for a diagnostic.

    Returns
    -------
    str
        Identifier claimed by the valid marker.

    Raises
    ------
    ValueError
        The marker syntax is invalid or another marker is still pending.
    """
    match = MARKER.fullmatch(line)
    if not match or pending:
        raise diagnostic(path, number, "malformed or orphaned tested-example marker")
    return match[1]


def validate_opening(opening: str, path: str, number: int) -> None:
    """Reject languages and Markdown fence structures the contracts do not support.

    Parameters
    ----------
    opening : str
        Complete opening fence line including its language.
    path : str
        Document label retained in examples and diagnostics.
    number : int
        One-based source line number for a diagnostic.

    Raises
    ------
    ValueError
        The fence structure or language is unsupported.
    """
    if opening not in ("```rust", "```rust,no_run", "```toml", "```bash"):
        raise diagnostic(path, number, "unsupported fence structure or language")


def validate_body_line(line: str, path: str, number: int) -> None:
    """Keep nested fences and markers out of an already open example.

    Parameters
    ----------
    line : str
        Logical source line without its line terminator.
    path : str
        Document label retained in examples and diagnostics.
    number : int
        One-based source line number for a diagnostic.

    Raises
    ------
    ValueError
        An open body contains a nested fence or marker-like token.
    """
    if re.search(r"```|~~~|tested-example", line):
        raise diagnostic(
            path, number, "unsupported nested fence or marker inside an example"
        )


def read_fence(
    lines: list[str], index: int, identifier: str, path: str
) -> tuple[Example, int]:
    """Consume one supported fence and return its example and next source index.

    Parameters
    ----------
    lines : list[str]
        Logical document lines without line terminators.
    index : int
        Zero-based index of the line to consume.
    identifier : str
        Stable identifier of a registered maintained example.
    path : str
        Document label retained in examples and diagnostics.

    Returns
    -------
    tuple[Example, int]
        Parsed example and zero-based index immediately after its closing fence.

    Raises
    ------
    ValueError
        The opening or body is unsupported, or the fence is unterminated.
    """
    opening = lines[index]
    validate_opening(opening, path, index + 1)
    body = []
    for cursor in range(index + 1, len(lines)):
        line = lines[cursor]
        if line == "```":
            example = Example(
                identifier, opening[3:], "\n".join(body) + "\n", path, index + 1
            )
            return example, cursor + 1
        validate_body_line(line, path, cursor + 1)
        body.append(line)
    raise diagnostic(path, len(lines), "unterminated fence or orphaned marker")


def require_marker(pending: str | None, path: str, number: int) -> str:
    """Require a claimed identifier before consuming a fence.

    Parameters
    ----------
    pending : str | None
        Identifier awaiting an opening fence, or None outside a marked block.
    path : str
        Document label retained in examples and diagnostics.
    number : int
        One-based source line number for a diagnostic.

    Returns
    -------
    str
        The pending identifier, after ruling out an unmarked fence.

    Raises
    ------
    ValueError
        The opening fence has no pending marker.
    """
    if not pending:
        raise diagnostic(path, number, "missing tested-example marker")
    return pending


def validate_adjacency(pending: str | None, line: str, path: str, number: int) -> None:
    """Allow only blank lines between a marker and its fence.

    Parameters
    ----------
    pending : str | None
        Identifier awaiting an opening fence, or None outside a marked block.
    line : str
        Logical source line without its line terminator.
    path : str
        Document label retained in examples and diagnostics.
    number : int
        One-based source line number for a diagnostic.

    Raises
    ------
    ValueError
        Nonblank content separates a marker from its fence.
    """
    if pending and line.strip():
        raise diagnostic(path, number, "marker must immediately precede its fence")


def scan_line(
    lines: list[str], index: int, pending: str | None, path: str
) -> tuple[str | None, int, Example | None]:
    """Consume a marker, a complete example, or ordinary document text.

    Parameters
    ----------
    lines : list[str]
        Logical document lines without line terminators.
    index : int
        Zero-based index of the line to consume.
    pending : str | None
        Identifier awaiting an opening fence, or None outside a marked block.
    path : str
        Document label retained in examples and diagnostics.

    Returns
    -------
    tuple[str | None, int, Example | None]
        Updated pending identifier, next zero-based source index and optional example.

    Raises
    ------
    ValueError
        A marker, fence or adjacency rule is violated at the current location.
    """
    line = lines[index]
    if "tested-example" in line:
        return marker_identifier(line, pending, path, index + 1), index + 1, None
    if contains_fence(line):
        identifier = require_marker(pending, path, index + 1)
        example, next_index = read_fence(lines, index, identifier, path)
        return None, next_index, example
    validate_adjacency(pending, line, path, index + 1)
    return pending, index + 1, None


def parse(text: str, path: str) -> list[Example]:
    """Parse top-level backtick fences, rejecting ambiguous Markdown containers.

    Parameters
    ----------
    text : str
        Complete Markdown document, with its original logical line order.
    path : str
        Document label retained in examples and diagnostics.

    Returns
    -------
    list[Example]
        Examples in source order with one-based opening locations and normalized bodies.

    Raises
    ------
    ValueError
        A marker or fence is malformed, unsupported, orphaned or unterminated.
    """
    lines = text.splitlines()
    result = []
    pending = None
    index = 0
    while index < len(lines):
        pending, index, example = scan_line(lines, index, pending, path)
        if example:
            result.append(example)
    if pending:
        raise diagnostic(path, len(lines), "unterminated fence or orphaned marker")
    return result


def load(root: Path) -> dict[str, Example]:
    """Load all documents and reject duplicate identifiers across documents.

    Parameters
    ----------
    root : Path
        Repository root containing the maintained documents and Cargo metadata.

    Returns
    -------
    dict[str, Example]
        All maintained examples indexed by their globally unique identifiers.

    Raises
    ------
    ValueError
        Parsing fails or an identifier occurs more than once across the documents.
    OSError
        Required repository files cannot be read.
    UnicodeDecodeError
        A maintained input is not valid UTF-8.
    """
    examples = {}
    for document in DOCUMENTS:
        for example in parse((root / document).read_text(encoding="utf-8"), document):
            if example.identifier in examples:
                raise example.fail("duplicate identifier")
            examples[example.identifier] = example
    return examples

"""Load every maintained fence with strict, source-located marker validation."""

import re
from dataclasses import dataclass
from pathlib import Path

DOCUMENTS = ("README.md", "docs/users-guide.md", "docs/v0-4-0-migration-guide.md")
MARKER = re.compile(r"<!-- tested-example: ([a-z][a-z0-9]*(?:-[a-z0-9]+)*) -->")


@dataclass(frozen=True)
class Example:
    """One example retains its source for actionable diagnostics."""

    identifier: str
    language: str
    body: str
    path: str
    line: int

    def fail(self, reason: str) -> ValueError:
        """Describe a failed semantic contract at its maintained source."""
        return ValueError(f"{self.path}:{self.line}: {self.identifier}: {reason}")


def diagnostic(path: str, number: int, reason: str) -> ValueError:
    """Attach a document location to a parser failure."""
    return ValueError(f"{path}:{number}: {reason}")


def contains_fence(line: str) -> bool:
    """Recognize fence-like text, including unsupported Markdown containers."""
    return re.search(r"```|~~~", line) is not None


def marker_identifier(line: str, pending: str | None, path: str, number: int) -> str:
    """Read a marker while rejecting invalid syntax and consecutive markers."""
    match = MARKER.fullmatch(line)
    if not match or pending:
        raise diagnostic(path, number, "malformed or orphaned tested-example marker")
    return match[1]


def validate_opening(opening: str, path: str, number: int) -> None:
    """Reject languages and Markdown fence structures the contracts do not support."""
    if opening not in ("```rust", "```rust,no_run", "```toml", "```bash"):
        raise diagnostic(path, number, "unsupported fence structure or language")


def validate_body_line(line: str, path: str, number: int) -> None:
    """Keep nested fences and markers out of an already open example."""
    if re.search(r"```|~~~|tested-example", line):
        raise diagnostic(
            path, number, "unsupported nested fence or marker inside an example"
        )


def read_fence(
    lines: list[str], index: int, identifier: str, path: str
) -> tuple[Example, int]:
    """Consume one supported fence and return its example and next source index."""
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
    """Require a claimed identifier before consuming a fence."""
    if not pending:
        raise diagnostic(path, number, "missing tested-example marker")
    return pending


def validate_adjacency(pending: str | None, line: str, path: str, number: int) -> None:
    """Allow only blank lines between a marker and its fence."""
    if pending and line.strip():
        raise diagnostic(path, number, "marker must immediately precede its fence")


def scan_line(lines: list[str], index: int, pending: str | None, path: str):
    """Consume a marker, a complete example, or ordinary document text."""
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
    """Parse top-level backtick fences, rejecting ambiguous Markdown containers."""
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
    """Load all documents and reject duplicate identifiers across documents."""
    examples = {}
    for document in DOCUMENTS:
        for example in parse((root / document).read_text(), document):
            if example.identifier in examples:
                raise example.fail("duplicate identifier")
            examples[example.identifier] = example
    return examples

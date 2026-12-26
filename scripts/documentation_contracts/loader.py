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


def parse(text: str, path: str) -> list[Example]:
    """Parse top-level backtick fences, rejecting ambiguous Markdown containers."""
    result = []
    pending = None
    opening = None
    body = []
    for number, line in enumerate(text.splitlines(), 1):

        def fail(reason: str, line_number: int = number) -> ValueError:
            """Attach the active document and line to a parser failure."""
            return ValueError(f"{path}:{line_number}: {reason}")

        if opening:
            if line == "```":
                identifier, _ = pending
                result.append(
                    Example(
                        identifier,
                        opening,
                        "\n".join(body) + "\n",
                        path,
                        number - len(body) - 1,
                    )
                )
                pending, opening, body = None, None, []
            elif "```" in line or "~~~" in line or "tested-example" in line:
                raise fail("unsupported nested fence or marker inside an example")
            else:
                body.append(line)
        elif "tested-example" in line:
            match = MARKER.fullmatch(line)
            if not match or pending:
                raise fail("malformed or orphaned tested-example marker")
            pending = (match[1], number)
        elif "```" in line or "~~~" in line:
            if not pending:
                raise fail("missing tested-example marker")
            if line not in ("```rust", "```rust,no_run", "```toml", "```bash"):
                raise fail("unsupported fence structure or language")
            opening = line[3:]
        elif pending and line.strip():
            raise fail("marker must immediately precede its fence")
    if opening or pending:
        raise ValueError(
            f"{path}:{len(text.splitlines())}: unterminated fence or orphaned marker"
        )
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

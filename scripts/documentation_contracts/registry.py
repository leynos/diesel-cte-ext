"""Explicit semantic dispositions for every maintained documentation example.

The documentation gate uses these identifiers to require a semantic disposition
for every maintained example. The tables distinguish historical manifests, live
dependency declarations, controlled commands and Rust execution contracts.
The entrypoint validates membership while generation.py and rust.py consume the
corresponding declarations and drivers.
"""

# Historical manifests describe the old release and must retain that meaning.
HISTORICAL: dict[str, list[str]] = {
    "migration-before-async": ["postgres"],
    "migration-before-feature": ["postgres", "diesel-async"],
    "migration-before-backend": [],
}
MANIFESTS: dict[str, tuple[list[str], bool]] = {
    "readme-dependency": (["postgres"], False),
    "guide-postgres": (["postgres"], False),
    "guide-sqlite": (["sqlite"], False),
    "migration-after-async": (["postgres", "async"], True),
    "migration-after-feature": (["postgres", "async"], True),
    "migration-after-backend": (["postgres"], False),
}
# Cargo example commands execute their maintained in-memory SQLite programs.
# Make commands resolve the real targets under --dry-run here. Their execution
# belongs to the normal sequential repository gates, avoiding recursive tests.
COMMANDS: dict[str, list[list[str]]] = {
    "readme-examples": [
        ["cargo", "run", "--example", "sqlite_fibonacci"],
        ["cargo", "run", "--example", "sqlite_directory"],
        ["cargo", "run", "--example", "sqlite_dsl_recursive"],
    ],
    "readme-gates": [["make", "check-fmt"], ["make", "lint"], ["make", "test"]],
}
# Fragment construction examples intentionally omit a termination predicate.
# Their drivers compile the exact body and compare complete rendered SQL, while
# bounded recursive examples execute against SQLite and PostgreSQL.
RUST: set[str] = {
    "readme-series",
    "readme-graph",
    "readme-fragments",
    "guide-names",
    "guide-parents",
    "guide-async",
    "guide-dsl",
    "guide-search",
    "guide-columns",
    "guide-fragments",
}

"""Explicit semantic dispositions for every maintained documentation example."""

# Historical manifests describe the old release and must retain that meaning.
HISTORICAL = {
    "migration-before-async": ["postgres"],
    "migration-before-feature": ["postgres", "diesel-async"],
    "migration-before-backend": [],
}
MANIFESTS = {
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
COMMANDS = {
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
RUST = {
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

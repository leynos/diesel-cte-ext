#!/usr/bin/env python3
"""Restore PostgreSQL timezone aliases lost during archive extraction.

The ``theseus-rs`` PostgreSQL archives store ``UTC`` and ``Etc/UTC`` as hard
links to ``UCT``. The extractor used by ``postgresql_embedded`` recreates
directories, regular files and symbolic links, but skips hard-link members. A
relocatable installation can therefore resolve ``UCT`` while ``UTC`` is
missing.

Diesel's ``PgConnection::establish`` runs ``SET TIME ZONE 'UTC'``, and
PostgreSQL rejects that with ``invalid value for parameter "TimeZone": "UTC"``
when the zone database has no ``UTC`` entry. Copying ``UCT`` to the missing
aliases restores the zones with identical content, because the archive defines
them as hard links to the same file.

Usage:

    python3 scripts/restore_postgres_timezone_aliases.py RUNTIME_ROOT [...]

Each root is searched for ``*/share/timezone`` directories, so callers may pass
the configured runtime directory or an installation whose version subdirectory
they do not know. The command is idempotent, leaves an existing alias alone, and
fails when a root contains no timezone database or the database lacks ``UCT``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

# Every alias is defined by the archive as a hard link to UCT.
ALIASES = ("UTC", "Etc/UTC")
SOURCE_ZONE = "UCT"


class RestoreError(Exception):
    """Raised when a runtime cannot supply the expected timezone database."""


def find_timezone_dirs(root: Path) -> list[Path]:
    """Return the PostgreSQL timezone databases beneath ``root``.

    The search accepts both a configured runtime directory, which holds one
    directory per installed version, and a single installation tree.
    """
    if not root.is_dir():
        raise RestoreError(f"runtime root does not exist: {root}")
    timezone_dirs = sorted(
        path for path in root.rglob("share/timezone") if path.is_dir()
    )
    if not timezone_dirs:
        raise RestoreError(f"no share/timezone directory beneath {root}")
    return timezone_dirs


def restore_alias(timezone_dir: Path, alias: str, source: Path) -> bool:
    """Copy ``source`` to ``alias`` unless the alias already exists.

    Returns whether the alias was written.
    """
    destination = timezone_dir / alias
    if destination.exists():
        return False
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return True


def require_source_zone(timezone_dir: Path) -> Path:
    """Return the ``UCT`` zone file, or fail when the layout has changed.

    A timezone database without ``UCT`` no longer matches the archive layout
    this repair was written for, so it fails rather than silently leaving
    Diesel without the zone it requires.
    """
    source = timezone_dir / SOURCE_ZONE
    if not source.is_file():
        raise RestoreError(
            f"{timezone_dir} has no {SOURCE_ZONE} zone to copy the aliases from"
        )
    return source


def restore_timezone_dir(timezone_dir: Path) -> int:
    """Restore every missing alias in one timezone database."""
    source = require_source_zone(timezone_dir)
    restored = 0
    for alias in ALIASES:
        if restore_alias(timezone_dir, alias, source):
            print(f"restored timezone alias {alias} from {SOURCE_ZONE} in {timezone_dir}")
            restored += 1
    return restored


def restore_root(root: Path) -> int:
    """Restore every missing alias beneath ``root`` and report how many."""
    return sum(restore_timezone_dir(directory) for directory in find_timezone_dirs(root))


def main(argv: list[str] | None = None) -> int:
    """Run the repair over each runtime root named on the command line."""
    arguments = sys.argv[1:] if argv is None else argv
    if not arguments:
        print(
            "restore-postgres-timezone-aliases: error: pass at least one runtime root",
            file=sys.stderr,
        )
        return 2

    try:
        restored = sum(restore_root(Path(root)) for root in arguments)
    except RestoreError as error:
        print(f"restore-postgres-timezone-aliases: error: {error}", file=sys.stderr)
        return 1

    print(f"timezone aliases restored: {restored}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
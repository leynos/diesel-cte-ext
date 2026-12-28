"""Prove release CLI text files remain UTF-8 under an ASCII process locale.

Subprocesses run the maintained CLI under an ASCII locale with Unicode fixture
files. This verifies that record and rehearsal use explicit UTF-8 reads rather
than inheriting a locale-dependent encoding from the workflow runner.
"""

import codecs
import os
import subprocess
import sys

import pytest
from release_cli_test import ROOT, VERSION, packaged, recorded
from release_test_files import ReleaseFiles, command_arguments

__all__ = ["packaged", "recorded"]


@pytest.mark.parametrize("command", ["record", "check-rehearsal"])
def test_utf8_release_files(
    recorded: tuple[ReleaseFiles, dict[str, str]], command: str
) -> None:
    """The real CLI must read non-ASCII manifest and report content under C locale."""
    files, _ = recorded
    manifest = files.manifest_path.read_text(encoding="utf-8")
    files.manifest_path.write_text(
        manifest + 'description = "Café release"\n', encoding="utf-8"
    )
    files.report.write_text(
        f"Résumé de répétition\nArchive checks against expected\n- diesel-cte-ext {VERSION}: verified (dry-run publish archive matches)\n",
        encoding="utf-8",
    )
    environment = os.environ | {
        "LC_ALL": "C",
        "PYTHONUTF8": "0",
        "PYTHONCOERCECLOCALE": "0",
    }
    encoding = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "import locale; print(locale.getpreferredencoding(False))",
        ],
        env=environment,
        encoding="ascii",
    ).strip()
    assert codecs.lookup(encoding).name == "ascii", (
        "Regression requires a process whose default text encoding is ASCII"
    )
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/release/release_candidate.py"),
            *command_arguments(command, files),
        ],
        cwd=files.manifest_path.parent,
        env=environment,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, (
        f"UTF-8 {command} input must work under ASCII locale, stderr={result.stderr!r}"
    )

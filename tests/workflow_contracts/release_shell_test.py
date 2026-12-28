"""Exercise release recovery and smoke-test cleanup without external services.

Invoke github-release.sh and consumer-smoke.sh with recording stand-ins
for gh and Cargo. Check draft recovery, publication ordering and disposable
consumer cleanup without credentials or network access.
"""

import hashlib
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TAG = "v0.4.0-beta1"
LOOKUP = "api repos/{owner}/{repo}/releases?per_page=100 --paginate --slurp"
FAKE = """#!/usr/bin/env bash
set -eu
echo "$*" >> "$LOG"
case "$1 ${2-}" in
    "api "*)
        case "$STATE" in
            server) echo "HTTP 500" >&2; exit 1 ;;
            ambiguous) echo "release not found" >&2; exit 4 ;;
            masked) echo "release not found" >&2; exit 1 ;;
            outage) echo "HTTP 503" >&2; exit 4 ;;
            absent) echo '[[{"tag_name":"older","draft":false}]]' ;;
            duplicate) echo '[[{"tag_name":"v0.4.0-beta1","draft":true},
                               {"tag_name":"v0.4.0-beta1","draft":false}]]' ;;
            unknown) echo '[[{"tag_name":"v0.4.0-beta1","draft":"false"}]]' ;;
            empty) echo '[]' ;;
            *) printf '[[{"tag_name":"older","draft":false}],[{"tag_name":"v0.4.0-beta1","draft":%s}]]' "$STATE" ;;
        esac ;;
    "release upload") exit "$FAIL" ;;
    "fetch ")
        cp Cargo.toml "$LOG.manifest"
        cp src/lib.rs "$LOG.source" ;;
    "test --offline") exit "$FAIL" ;;
esac
"""


def _run(
    root: Path, command: list[str], *, state: str = "absent", fail: int = 0
) -> tuple[int, list[str]]:
    """Run a disposable copy so even failed cleanup cannot affect another test."""
    script, *args = command
    directory = root / "scripts/release"
    directory.mkdir(parents=True)
    source = Path("tests/packaged_consumer/sqlite-baseline/src/lib.rs")
    (root / source).parent.mkdir(parents=True)
    shutil.copy(ROOT / source, root / source)
    shutil.copy(ROOT / "scripts/release" / script, directory)
    for name in ("gh", "cargo"):
        stub = root / name
        stub.write_text(FAKE, encoding="utf-8")
        stub.chmod(0o700)
    log = root / "calls"
    log.touch()
    result = subprocess.run(
        ["bash", str(directory / script), *args],
        cwd=root,
        env={
            "LOG": str(log),
            "STATE": state,
            "FAIL": str(fail),
            "PATH": f"{root}:{os.defpath}",
        },
        check=False,
        timeout=15,
    )
    return result.returncode, log.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize(
    ("state", "tag", "fail"),
    [("absent", TAG, 0), ("absent", "v0.4.0", 0), ("true", TAG, 0), ("true", TAG, 9)],
)
def test_complete_draft(tmp_path: Path, state: str, tag: str, fail: int) -> None:
    """Only make a draft public after attaching the complete candidate.

    Parameters
    ----------
    tmp_path : Path
        Isolated repository with synthetic assets.
    state : str
        Missing release or existing draft.
    tag : str
        Stable or prerelease version.
    fail : int
        Simulated upload result.
    """
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "test.crate").write_bytes(b"archive")
    (assets / "candidate.json").write_text("{}", encoding="utf-8")
    notes = tmp_path / f"docs/releases/{tag}.md"
    if tag == TAG:
        notes.parent.mkdir(parents=True)
        notes.write_text("Beta notes", encoding="utf-8")
    status, calls = _run(
        tmp_path, ["github-release.sh", tag, "assets"], state=state, fail=fail
    )
    expected = [LOOKUP]
    if state == "absent":
        flags = (
            f"--notes-file docs/releases/{tag}.md" if tag == TAG else "--generate-notes"
        )
        suffix = " --prerelease" if tag == TAG else ""
        expected.append(
            f"release create {tag} --draft --verify-tag {flags} --title {tag}{suffix}"
        )
    expected.append(
        f"release upload {tag} --clobber assets/test.crate assets/SHA256SUMS assets/candidate.json"
    )
    if not fail:
        expected.append(f"release edit {tag} --draft=false")
    assert status == fail, "upload failures must propagate"
    assert calls == expected, "draft recovery must preserve release and asset order"
    digest = hashlib.sha256(b"archive").hexdigest()
    assert (assets / "SHA256SUMS").read_text(
        encoding="utf-8"
    ) == f"{digest}  test.crate\n", (
        "release checksum must identify the uploaded archive"
    )


def test_public_release(tmp_path: Path) -> None:
    """Keep an existing public release intact.

    Parameters
    ----------
    tmp_path : Path
        Disposable repository without assets.
    """
    status, calls = _run(tmp_path, ["github-release.sh", TAG, "assets"], state="false")
    assert status == 0, "an existing public release should be a successful no-op"
    assert calls == [LOOKUP], "public releases must never be edited or overwritten"


@pytest.mark.parametrize(
    ("script", "args"),
    [
        ("github-release.sh", [TAG]),
        ("consumer-smoke.sh", []),
        ("consumer-smoke.sh", ["0.4.x"]),
        ("consumer-smoke.sh", ["0.4.0", "extra"]),
    ],
)
def test_usage(tmp_path: Path, script: str, args: list[str]) -> None:
    """Refuse invalid inputs before any command or workspace creation.

    Parameters
    ----------
    tmp_path : Path
        Disposable repository.
    script : str
        Release entry point.
    args : list[str]
        Invalid invocation.
    """
    status, calls = _run(tmp_path, [script, *args])
    assert status == 2, "invalid usage must return 2"
    assert not calls, "invalid inputs must not invoke gh or Cargo"
    assert not (tmp_path / "target").exists(), "validation must precede setup"


@pytest.mark.parametrize("fail", [0, 7])
def test_consumer_cleanup(tmp_path: Path, fail: int) -> None:
    """Use the exact published version and clean up even on a failed build.

    Parameters
    ----------
    tmp_path : Path
        Disposable repository where Cargo records the fixture.
    fail : int
        Exit code for the offline warm-up.
    """
    status, calls = _run(tmp_path, ["consumer-smoke.sh", TAG[1:]], fail=fail)
    assert status == fail, "warm-up failures must propagate"
    expected = ["fetch", "test --offline --all-targets --no-run"]
    if not fail:
        expected.append("test --offline --all-targets")
    assert calls == expected, "offline execution requires successful warm-up"
    manifest = tomllib.loads((tmp_path / "calls.manifest").read_text(encoding="utf-8"))
    assert manifest["dependencies"]["diesel-cte-ext"] == {
        "version": "=" + TAG[1:],
        "features": ["sqlite"],
        "default-features": False,
    }, "smoke test must select only SQLite on the exact candidate"
    source = ROOT / "tests/packaged_consumer/sqlite-baseline/src/lib.rs"
    assert (tmp_path / "calls.source").read_bytes() == source.read_bytes(), (
        "smoke test must execute the qualified SQLite probe"
    )
    assert not list((tmp_path / "target").iterdir()), "consumer workspace leaked"


def test_lading_refuses_missing_digests() -> None:
    """Exercise Make's refusal and inspect the planned command without uploading."""
    import shlex

    config = tomllib.loads((ROOT / "lading.toml").read_text(encoding="utf-8"))
    assert config["publish"]["order"] == ["diesel-cte-ext"], (
        "Lading must publish only diesel-cte-ext"
    )
    assert ".git" not in config["publish"]["stage_exclude"], (
        "Staging must preserve Git metadata"
    )
    command = ["make", "--dry-run", "publish-crates"]
    refused = subprocess.run(
        command + ["EXPECTED_DIGESTS="],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode != 0 and "requires EXPECTED_DIGESTS" in refused.stderr, (
        "Make must refuse publication without qualified digests"
    )
    planned = subprocess.check_output(
        command + ["EXPECTED_DIGESTS=record"], cwd=ROOT, text=True
    )
    args = shlex.split(planned)
    assert "--live" in args and "--forbid-dirty" in args, (
        "Live upload must reject a dirty working tree"
    )
    assert args[args.index("--expect-digests") + 1] == "record", (
        "Lading must receive the supplied digest record"
    )


@pytest.mark.parametrize(
    ("state", "code"),
    [
        ("server", 1),
        ("ambiguous", 4),
        ("outage", 4),
        ("masked", 1),
        ("unknown", 5),
        ("empty", 5),
        ("duplicate", 5),
    ],
)
def test_release_lookup_failure(
    tmp_path: Path, state: str, code: int, capfd: pytest.CaptureFixture[str]
) -> None:
    """Stop before draft creation on ambiguous release lookups.

    Parameters
    ----------
    tmp_path : Path
        Disposable release workspace.
    state : str
        Transport failure or unexpected successful response.
    code : int
        Expected exit status.
    capfd : pytest.CaptureFixture[str]
        Capture the script diagnostic from the child process.
    """
    status, calls = _run(tmp_path, ["github-release.sh", TAG, "assets"], state=state)
    assert status == code, "an ambiguous lookup must fail closed"
    assert calls == [LOOKUP], "a failed lookup must not create or alter a release"
    expected = {
        "outage": "HTTP 503",
        "server": "HTTP 500",
        "masked": "release not found",
        "ambiguous": "release not found",
    }.get(state, "Unexpected release state")
    assert expected in capfd.readouterr().err, "lookup failures must remain diagnosable"

"""Exercise the release commands used by the workflows against real archives."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import sys
import tarfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/release"))
SPEC = importlib.util.spec_from_file_location(
    "release_cli_subject", ROOT / "scripts/release/release_candidate.py"
)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)
COMMIT = "a" * 40
VERSION = "0.4.0-beta1"


def archive_file(directory: Path, commit: str = COMMIT, dirty: bool = False) -> Path:
    """Write a real Cargo archive with normalized package and VCS metadata."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"diesel-cte-ext-{VERSION}.crate"
    members = {
        "Cargo.toml": f'[package]\nname="diesel-cte-ext"\nversion="{VERSION}"\n',
        ".cargo_vcs_info.json": json.dumps({"git": {"sha1": commit, "dirty": dirty}}),
    }
    with tarfile.open(path, "w:gz") as archive:
        for name, text in members.items():
            content = text.encode()
            info = tarfile.TarInfo(f"diesel-cte-ext-{VERSION}/{name}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return path


@pytest.fixture
def candidate() -> dict[str, str]:
    """Return a tagged candidate usable by the pure registry boundary."""
    return {
        "name": release.NAME,
        "version": VERSION,
        "tag": f"v{VERSION}",
        "commit": COMMIT,
        "sha256": "b" * 64,
    }


@pytest.fixture
def packaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> argparse.Namespace:
    """Create a fresh manifest and archive for the record command."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Cargo.toml").write_text(
        f'[package]\nname="diesel-cte-ext"\nversion="{VERSION}"\n'
    )
    archive_file(tmp_path / "packages")
    return argparse.Namespace(
        candidate=tmp_path / "retained/candidate.json",
        package_directory=tmp_path / "packages",
        commit=COMMIT,
        tag=f"v{VERSION}",
        github_output=tmp_path / "github-output",
        output=tmp_path / "digests",
        report=tmp_path / "report",
    )


@pytest.fixture
def recorded(packaged: argparse.Namespace) -> tuple[argparse.Namespace, dict[str, str]]:
    """Retain a real archive for subsequent command tests."""
    release.record(packaged)
    return packaged, release.read_candidate(packaged.candidate)


@pytest.mark.parametrize("decision", [(None, "publish"), ("b" * 64, "skip")])
def test_write_survey(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    candidate: dict[str, str],
    decision: tuple[str | None, str],
) -> None:
    """Registry observation must produce the exact protected-job decision output."""
    checksum, action = decision
    observed = []

    def registry(value: dict[str, str], opener: release.Opener) -> str | None:
        """Observe which candidate the orchestration submits to the registry."""
        observed.append(value)
        return checksum

    monkeypatch.setattr(release, "registry_checksum", registry)
    output = tmp_path / "github-output"
    output.write_text("existing=retained\n")
    release.write_survey(argparse.Namespace(github_output=output), candidate)
    assert observed == [candidate], (
        "survey must consult the candidate's registry version"
    )
    assert (
        output.read_text() == f"existing=retained\naction={action}\nversion={VERSION}\n"
    ), (
        "Expected output.read_text() == f'existing=retained\\naction={action}\\nversion={VERSION}\\n'"
    )


def test_write_survey_conflicting_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, candidate: dict[str, str]
) -> None:
    """A conflicting tagged release must refuse before any workflow output write."""
    monkeypatch.setattr(release, "registry_checksum", lambda value, opener: "c" * 64)
    output = tmp_path / "github-output"
    output.write_text("existing=retained\n")
    with pytest.raises(ValueError, match="different bytes"):
        release.write_survey(argparse.Namespace(github_output=output), candidate)
    assert output.read_text() == "existing=retained\n", (
        "refusal must not authorize upload"
    )


def test_registry_absence(candidate: dict[str, str]) -> None:
    """A genuine 404 permits a new publication."""

    def missing(request: Request, timeout: int) -> None:
        """Model the registry response for an unpublished version."""
        assert (
            request.full_url
            == f"https://crates.io/api/v1/crates/diesel-cte-ext/{VERSION}"
        ), (
            "Expected request.full_url == f'https://crates.io/api/v1/crates/diesel-cte-ext/{VERSION}'"
        )
        assert timeout == 30, "Expected timeout == 30"
        raise HTTPError(request.full_url, 404, "not found", {}, None)

    assert release.registry_checksum(candidate, missing) is None, (
        "Expected release.registry_checksum(candidate, missing) is None"
    )


@pytest.mark.parametrize(
    "changes", [{}, {"yanked": True}, {"num": "0.3.0"}, {"crate": "other"}]
)
def test_registry_metadata(
    candidate: dict[str, str], changes: dict[str, str | bool]
) -> None:
    """Only a matching, unyanked registry version returns its checksum."""
    metadata = {
        "crate": release.NAME,
        "num": VERSION,
        "yanked": False,
        "checksum": candidate["sha256"],
    }
    metadata.update(changes)

    def response(request: Request, timeout: int) -> io.BytesIO:
        """Return the controlled registry metadata as a bounded byte stream."""
        return io.BytesIO(json.dumps({"version": metadata}).encode())

    if changes:
        with pytest.raises(ValueError, match="registry version differs or is yanked"):
            release.registry_checksum(candidate, response)
    else:
        assert release.registry_checksum(candidate, response) == candidate["sha256"], (
            "Expected release.registry_checksum(candidate, response) == candidate['sha256']"
        )


def test_record_and_check(packaged: argparse.Namespace) -> None:
    """Record real bytes, retain them, and accept their reproduced package."""
    source = packaged.package_directory / f"diesel-cte-ext-{VERSION}.crate"
    expected = hashlib.sha256(source.read_bytes()).hexdigest()
    release.record(packaged)
    candidate = release.read_candidate(packaged.candidate)
    assert candidate == {
        "name": release.NAME,
        "version": VERSION,
        "tag": f"v{VERSION}",
        "commit": COMMIT,
        "sha256": expected,
    }, (
        "Expected candidate == dict(name=release.NAME, version=VERSION, tag=f'v{VERSION}', commit=COMMIT, sha256=expected)"
    )
    assert (
        packaged.candidate.parent / source.name
    ).read_bytes() == source.read_bytes(), (
        "Expected (packaged.candidate.parent / source.name).read_bytes() == source.read_bytes()"
    )
    release.check_candidate(packaged, candidate)


@pytest.mark.parametrize("commit,dirty", [("c" * 40, False), (COMMIT, True)])
def test_record_refuses_unqualified_source(
    packaged: argparse.Namespace, commit: str, dirty: bool
) -> None:
    """Dirty or differently committed archives must never become candidates."""
    archive_file(packaged.package_directory, commit, dirty)
    with pytest.raises(ValueError, match="clean candidate commit"):
        release.record(packaged)
    assert not packaged.candidate.exists(), (
        "invalid source must not produce a candidate"
    )


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("sha256", "c" * 64, "reproduced archive differs"),
        ("commit", "c" * 40, "commit or tag differs"),
        ("tag", "v0.3.0", "commit or tag differs"),
    ],
)
def test_check_candidate_refuses(
    recorded: tuple[argparse.Namespace, dict[str, str]],
    field: str,
    value: str,
    reason: str,
) -> None:
    """Qualification binds package bytes, source commit, and tag simultaneously."""
    args, candidate = recorded
    candidate[field] = value
    with pytest.raises(ValueError, match=reason):
        release.check_candidate(args, candidate)


def test_verify_candidate(
    recorded: tuple[argparse.Namespace, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A valid retained archive reaches public registry verification."""
    args, candidate = recorded
    observed = []
    monkeypatch.setattr(release, "verify", lambda value, opener: observed.append(value))
    release.verify_candidate(args, candidate)
    assert observed == [candidate], "archive checks must lead to registry verification"


@pytest.mark.parametrize(
    "failure",
    [
        ("sha256", "c" * 64, "retained archive differs"),
        ("commit", "c" * 40, "verification identity differs"),
        ("tag", "v0.3.0", "verification identity differs"),
    ],
)
def test_verify_candidate_refuses(
    recorded: tuple[argparse.Namespace, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[str, str, str],
) -> None:
    """Invalid retained identity must stop before contacting the public registry."""
    field, value, reason = failure
    args, candidate = recorded
    candidate[field] = value
    observed = []
    monkeypatch.setattr(release, "verify", lambda value, opener: observed.append(value))
    with pytest.raises(ValueError, match=reason):
        release.verify_candidate(args, candidate)
    assert observed == [], (
        "registry verification must not hide a retained identity failure"
    )


@pytest.mark.parametrize("valid", [True, False])
def test_check_rehearsal_file(
    recorded: tuple[argparse.Namespace, dict[str, str]], valid: bool
) -> None:
    """The workflow command reads its report and rejects an unverified outcome."""
    args, candidate = recorded
    outcome = "verified (dry-run publish archive matches)" if valid else "unverified"
    args.report.write_text(
        f"Archive checks against expected\n- diesel-cte-ext {VERSION}: {outcome}\n"
    )
    if valid:
        release.check_rehearsal(args, candidate)
    else:
        with pytest.raises(ValueError, match="must verify exactly"):
            release.check_rehearsal(args, candidate)


def test_main_refusal(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A malformed candidate produces an actionable failure exit code."""
    path = tmp_path / "invalid.json"
    path.write_text("{}")
    assert (
        release.main(
            ["digests", "--candidate", str(path), "--output", str(tmp_path / "digests")]
        )
        == 1
    ), "Expected release.main(['digests', '--candidate', str(path)]) == 1"
    error = capsys.readouterr().err
    assert error.startswith("release candidate refused: "), (
        "CLI must identify candidate refusals on stderr"
    )
    assert "missing or unknown fields" in error, (
        "Expected 'missing or unknown fields' in error"
    )


def test_main_record_and_digests(packaged: argparse.Namespace) -> None:
    """The public command interface records identity and renders Lading digests."""
    result = release.main(
        [
            "record",
            "--candidate",
            str(packaged.candidate),
            "--package-directory",
            str(packaged.package_directory),
            "--commit",
            COMMIT,
            "--tag",
            f"v{VERSION}",
        ]
    )
    assert result == 0, "record command must retain a valid package"
    assert (
        release.main(
            [
                "digests",
                "--candidate",
                str(packaged.candidate),
                "--output",
                str(packaged.output),
            ]
        )
        == 0
    ), (
        "Expected release.main(['digests', '--candidate', str(packaged.candidate), '--output', str(packaged.output)]) == 0"
    )
    candidate = release.read_candidate(packaged.candidate)
    assert (
        packaged.output.read_text()
        == f"{candidate['sha256']}  diesel-cte-ext-{VERSION}.crate\n"
    ), (
        "Expected packaged.output.read_text() == f'{candidate['sha256']}  diesel-cte-ext-{VERSION}.crate\\n'"
    )


def test_verify_candidate_checks_archive_provenance(
    recorded: tuple[argparse.Namespace, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Matching digests alone cannot bless an archive from another commit."""
    args, candidate = recorded
    path = archive_file(args.candidate.parent, commit="c" * 40)
    candidate["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    observed = []
    monkeypatch.setattr(release, "verify", lambda value, opener: observed.append(value))
    with pytest.raises(ValueError, match="clean candidate commit"):
        release.verify_candidate(args, candidate)
    assert observed == [], "source provenance must be verified before registry access"


@pytest.mark.parametrize(
    "command,required",
    [
        ("record", "package-directory"),
        ("record", "commit"),
        ("check", "package-directory"),
        ("check", "commit"),
        ("digests", "output"),
        ("survey", "github-output"),
        ("verify", "commit"),
        ("check-rehearsal", "report"),
    ],
)
def test_main_requires_command_arguments(
    recorded: tuple[argparse.Namespace, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    command: str,
    required: str,
) -> None:
    """Reject absent command inputs during parsing before candidate effects."""
    args, _ = recorded
    with pytest.raises(SystemExit) as failure:
        release.main([command, "--candidate", str(args.candidate)])
    assert failure.value.code == 2, (
        "Missing command inputs must exit with usage status 2"
    )
    error = capsys.readouterr().err
    assert "--" + required in error, (
        "Usage diagnostic must identify the missing command input"
    )
    assert "Traceback" not in error, "Missing arguments must never produce a traceback"

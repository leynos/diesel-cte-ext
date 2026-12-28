"""Exercise release decision messages and explicit GitHub summary output.

These CLI contracts use the retained candidate fixtures and controlled registry
responses. They verify the workflow's observable decision path without reading
ambient environment variables or writing a real runner summary file.
"""

import io
from urllib.request import Request

import pytest
from release_cli_test import packaged, recorded, release
from release_http_fakes import RegistryHTTP, version_metadata
from release_test_files import ReleaseFiles, command_arguments

__all__ = ["packaged", "recorded"]


@pytest.mark.parametrize("published", [False, True])
def test_survey_decision_log_and_summary(
    recorded: tuple[ReleaseFiles, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    published: bool,
) -> None:
    """Publish and skip decisions must appear identically in logs and summaries."""
    files, candidate = recorded
    summary = files.github_output.parent / "step-summary"
    summary.write_text("Préparation\n", encoding="utf-8")
    http = RegistryHTTP(version_metadata(candidate) if published else None)
    environment = {
        "GITHUB_STEP_SUMMARY": str(summary),
        "CARGO_REGISTRY_TOKEN": "unused-test-token",
    }
    result = release.main(
        command_arguments("survey", files), opener=http, environment=environment
    )
    action = "skip" if published else "publish"
    expected = f"survey crate={candidate['name']} version={candidate['version']} registry_checksum_exists={str(published).lower()} action={action}\n"
    assert result == 0, "A safe survey decision must succeed"
    output = capsys.readouterr()
    assert output.err == expected, (
        "Survey log must identify the operation, version, registry presence and action"
    )
    assert output.out == "", "Survey diagnostics must use stderr consistently"
    assert summary.read_text(encoding="utf-8") == "Préparation\n" + expected, (
        "Summary must preserve existing UTF-8 content and append the same decision line"
    )
    assert (
        files.github_output.read_text(encoding="utf-8")
        == f"action={action}\nversion={candidate['version']}\n"
    ), "Readable diagnostics must preserve downstream workflow outputs"
    assert candidate["sha256"] not in expected, (
        "Survey messages must omit archive digests"
    )
    assert "unused-test-token" not in expected, "Survey messages must omit credentials"


def test_verify_success_log(
    recorded: tuple[ReleaseFiles, dict[str, str]], capsys: pytest.CaptureFixture[str]
) -> None:
    """Successful registry verification must name the exact admitted identity."""
    files, candidate = recorded
    archive = (
        files.candidate.parent / f"{candidate['name']}-{candidate['version']}.crate"
    )
    http = RegistryHTTP(version_metadata(candidate), archive.read_bytes())
    assert release.main(command_arguments("verify", files), opener=http) == 0, (
        "Qualified registry bytes must pass verification"
    )
    expected = f"verify version={candidate['version']} commit={candidate['commit']} tag={candidate['tag']} registry_checksum=matched_candidate\n"
    assert capsys.readouterr().err == expected, (
        "Verification must report successful checksum matching for the exact candidate identity"
    )


def test_invalid_registry_json(
    recorded: tuple[ReleaseFiles, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject syntactically invalid JSON before checking registry fields.

    Parameters
    ----------
    recorded : tuple[ReleaseFiles, dict[str, str]]
        Qualified candidate and paths for a real CLI invocation.
    capsys : pytest.CaptureFixture[str]
        Capture the command diagnostic.
    """
    files, _ = recorded

    def opener(request: Request, *, timeout: float) -> io.BytesIO:
        """Return a malformed body through the normal HTTP transport seam."""
        return io.BytesIO(b"{invalid-json")

    assert release.main(command_arguments("survey", files), opener=opener) == 1, (
        "Malformed registry JSON must refuse publication"
    )
    message = capsys.readouterr().err
    assert message.startswith("release candidate refused (survey): "), (
        "Refusal diagnostic must name the failing subcommand"
    )
    assert "Traceback" not in message, (
        "Malformed external data must not expose a top-level traceback"
    )
    assert not files.github_output.exists(), (
        "Registry refusal must not emit an upload decision"
    )


@pytest.mark.parametrize(
    "package",
    ['name="other"\nversion="0.4.0-beta1"', 'name="diesel-cte-ext"\nversion=123'],
)
def test_invalid_manifest_is_not_retained(
    packaged: ReleaseFiles, capsys: pytest.CaptureFixture[str], package: str
) -> None:
    """Manifest identity rejection must precede archive retention effects."""
    packaged.manifest_path.write_text("[package]\n" + package + "\n", encoding="utf-8")
    assert release.main(command_arguments("record", packaged)) == 1, (
        "Invalid manifest identity must fail the record CLI"
    )
    assert (
        "release candidate refused (record): invalid manifest identity"
        in capsys.readouterr().err
    ), "Record refusal must identify the failed manifest contract"
    assert not packaged.candidate.parent.exists(), (
        "Invalid manifest identity must not create retained candidate files"
    )

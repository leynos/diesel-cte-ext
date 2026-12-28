"""Exercise every release CLI command through its public argument boundary."""

from __future__ import annotations

import argparse
import io
import json
import shlex
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request

import pytest
import yaml
from release_cli_test import COMMIT, ROOT, VERSION, packaged, recorded, release

__all__ = ["packaged", "recorded"]

import release_artifact as artifact
import release_commands as commands
import release_registry as registry

COMMANDS = ("record", "check", "survey", "digests", "verify", "check-rehearsal")


def command_arguments(command: str, args: argparse.Namespace) -> list[str]:
    """Render the real required arguments for one release command.

    Parameters
    ----------
    command : str
        Release subcommand whose arguments are required.
    args : argparse.Namespace
        Paths created by the qualified archive fixture.

    Returns
    -------
    list[str]
        Arguments accepted by the real command parser.
    """
    options = {
        "record": [
            "--manifest-path",
            str(args.manifest_path),
            "--package-directory",
            str(args.package_directory),
            "--commit",
            COMMIT,
            "--tag",
            f"v{VERSION}",
        ],
        "check": [
            "--package-directory",
            str(args.package_directory),
            "--commit",
            COMMIT,
            "--tag",
            f"v{VERSION}",
        ],
        "survey": ["--github-output", str(args.github_output)],
        "digests": ["--output", str(args.output)],
        "verify": ["--commit", COMMIT, "--tag", f"v{VERSION}"],
        "check-rehearsal": ["--report", str(args.report)],
    }
    return [command, "--candidate", str(args.candidate), *options[command]]


def registry_opener(candidate: dict[str, str], archive: bytes) -> registry.Opener:
    """Serve registry metadata and archive bytes through the injected HTTP seam.

    Parameters
    ----------
    candidate : dict[str, str]
        Qualified identity returned in registry metadata.
    archive : bytes
        Bytes returned by the public archive download.

    Returns
    -------
    registry.Opener
        Controlled HTTP adapter that never uses the network.
    """
    metadata = {
        "crate": registry.NAME,
        "num": VERSION,
        "yanked": False,
        "checksum": candidate["sha256"],
    }

    def open_request(request: Request, *, timeout: float) -> io.BytesIO:
        """Return metadata or public bytes while checking the transport contract."""
        assert timeout == 30, "Registry requests must have bounded transport timeouts"
        if request.full_url.startswith("https://crates.io/api/v1/"):
            return io.BytesIO(json.dumps({"version": metadata}).encode())
        assert (
            request.full_url
            == f"https://static.crates.io/crates/diesel-cte-ext/diesel-cte-ext-{VERSION}.crate"
        ), "Verification must download the exact version's public archive"
        return io.BytesIO(archive)

    return open_request


def write_report(args: argparse.Namespace) -> None:
    """Provide the verified rehearsal outcome expected by the single crate gate.

    Parameters
    ----------
    args : argparse.Namespace
        Destination report path owned by the test fixture.
    """
    args.report.write_text(
        f"Archive checks against expected\n- diesel-cte-ext {VERSION}: verified (dry-run publish archive matches)\n"
    )


@pytest.mark.parametrize("command", COMMANDS)
def test_main_valid_command(
    recorded: tuple[argparse.Namespace, dict[str, str]], command: str
) -> None:
    """Every workflow command accepts qualified bytes and its documented arguments."""
    args, candidate = recorded
    write_report(args)
    archive = (args.candidate.parent / artifact.filename(candidate)).read_bytes()
    result = release.main(
        command_arguments(command, args), opener=registry_opener(candidate, archive)
    )
    assert result == 0, f"The valid {command} command must succeed"
    if command == "digests":
        assert (
            args.output.read_text()
            == f"{candidate['sha256']}  diesel-cte-ext-{VERSION}.crate\n"
        ), "Digest command must render the qualified archive digest"
    if command == "survey":
        assert args.github_output.read_text() == f"action=skip\nversion={VERSION}\n", (
            "An identical published release must skip upload"
        )


@pytest.mark.parametrize("command", COMMANDS)
def test_main_refused_command(
    recorded: tuple[argparse.Namespace, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> None:
    """Each command reports refusal through exit status and an actionable diagnostic."""
    args, candidate = recorded
    argv = command_arguments(command, args)
    if command == "record":
        argv[-1] = "v0.3.0"
    else:
        args.candidate.write_text("{}")
    result = release.main(argv, opener=registry_opener(candidate, b"unused"))
    assert result == 1, f"The invalid {command} candidate must be refused"
    error = capsys.readouterr().err
    assert error.startswith("release candidate refused: "), (
        f"The {command} refusal must explain its cause"
    )
    assert "Traceback" not in error, (
        f"The {command} refusal must use the CLI error boundary"
    )


@pytest.mark.parametrize("published", [False, True])
def test_write_survey_injected_http(
    recorded: tuple[argparse.Namespace, dict[str, str]], published: bool
) -> None:
    """Compose a real registry query, policy decision, and workflow output write."""
    args, candidate = recorded
    archive = (args.candidate.parent / artifact.filename(candidate)).read_bytes()
    existing = registry_opener(candidate, archive)

    def opener(request: Request, *, timeout: float) -> io.BytesIO:
        """Model the presence or absence of the qualified version in crates.io."""
        if not published:
            raise HTTPError(request.full_url, 404, "not found", {}, None)
        return existing(request, timeout=timeout)

    commands.write_survey(args.github_output, candidate, opener=opener)
    action = "skip" if published else "publish"
    assert args.github_output.read_text() == f"action={action}\nversion={VERSION}\n", (
        "The observed registry state must control the workflow decision"
    )


def test_main_verifies_registry_bytes(
    recorded: tuple[argparse.Namespace, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Matching metadata cannot authorize a different downloaded archive."""
    args, candidate = recorded
    result = release.main(
        command_arguments("verify", args),
        opener=registry_opener(candidate, b"corrupt archive"),
    )
    assert result == 1, "Verification must refuse corrupted registry archive bytes"
    assert "published archive differs" in capsys.readouterr().err, (
        "CLI refusal must report the archive mismatch"
    )


def workflow_commands() -> list[list[str]]:
    """Load CLI calls directly from maintained release workflow run steps.

    Returns
    -------
    list[list[str]]
        Release CLI invocations extracted from all maintained release workflows.
    """
    calls = []
    for path in (ROOT / ".github/workflows").glob("release*.yml"):
        document = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        calls.extend(document_commands(document))
    return calls


def document_commands(document: dict[str, Any]) -> list[list[str]]:
    """Extract literal CLI calls while leaving shell expressions as argument values.

    Parameters
    ----------
    document : dict[str, Any]
        Parsed workflow whose run steps supply command arguments.

    Returns
    -------
    list[list[str]]
        Tokenized release CLI calls across every job.
    """
    calls = []
    for job in document["jobs"].values():
        scripts = [step["run"] for step in job.get("steps", []) if "run" in step]
        for script in scripts:
            calls.extend(script_commands(script))
    return calls


def script_commands(script: str) -> list[list[str]]:
    """Tokenize continued shell lines without executing any workflow content.

    Parameters
    ----------
    script : str
        Shell step text inspected as data without execution.

    Returns
    -------
    list[list[str]]
        Release CLI arguments with shell substitutions preserved as literal values.
    """
    marker = "scripts/release/release_candidate.py"
    return [
        shlex.split(line.split(marker, 1)[1])
        for line in script.replace("\\\n", " ").splitlines()
        if marker in line
    ]


@pytest.mark.parametrize("argv", workflow_commands())
def test_workflow_command_parser(argv: list[str]) -> None:
    """Every maintained workflow invocation satisfies command-specific requirements."""
    parsed = release.build_parser().parse_args(argv)
    assert parsed.command in COMMANDS, (
        "Workflow must invoke a supported release command"
    )


@pytest.mark.parametrize(
    "command,required",
    [
        ("record", "manifest-path"),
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
def test_main_requires_individual_argument(
    recorded: tuple[argparse.Namespace, dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    command: str,
    required: str,
) -> None:
    """Removing just one required option must fail despite every other valid input."""
    args, _ = recorded
    argv = command_arguments(command, args)
    position = argv.index("--" + required)
    del argv[position : position + 2]
    with pytest.raises(SystemExit) as failure:
        release.main(argv)
    assert failure.value.code == 2, "Missing input must produce usage exit status 2"
    error = capsys.readouterr().err
    assert f"required: --{required}" in error, (
        "Diagnostic must name the single missing argument"
    )
    assert "Traceback" not in error, (
        "Missing command arguments must not produce tracebacks"
    )

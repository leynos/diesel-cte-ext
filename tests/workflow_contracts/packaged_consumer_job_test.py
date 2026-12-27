"""Contract tests for the packaged-consumer qualification job.

The ``packaged-consumer`` job packages the exact candidate archive and runs
fresh resolver-2 consumers against it. These tests pin the declarative parts
whose loss would turn the gate into something unrepresentative: the Make
target it runs, the credential-free checkout, the linker setup required by the
build standard, and the always-run bounded diagnostics upload.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
MAKEFILE_PATH = ROOT / "Makefile"
JOB_NAME = "packaged-consumer"
STEP_NAME = "Test packaged consumers"
UPLOAD_NAME = "Upload packaged consumer diagnostics"
DIAGNOSTICS_PATH = "target/packaged-consumer/diagnostics"


def _job() -> dict[str, object]:
    """Return the packaged-consumer job of the CI workflow."""
    workflow = yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))
    job = workflow["jobs"][JOB_NAME]
    assert isinstance(job, dict), f"ci.yml must define a {JOB_NAME} job"
    return job


def _steps(job: dict[str, object]) -> list[dict[str, object]]:
    """Return the job's steps as mappings."""
    steps = job["steps"]
    assert isinstance(steps, list), "the job must declare steps"
    return steps


def _step_named(name: str) -> dict[str, object]:
    """Return the one step with the given name."""
    matching = [step for step in _steps(_job()) if step.get("name") == name]
    assert len(matching) == 1, f"expected one step named {name!r}"
    return matching[0]


def test_the_job_runs_the_packaged_consumer_target() -> None:
    """The gate runs the same Make target as the developer workflow."""
    step = _step_named(STEP_NAME)
    assert step["run"] == "make test-packaged-consumer", step


def test_the_job_checks_out_without_credentials() -> None:
    """The checkout stores no token and the job has read-only contents."""
    checkout = _steps(_job())[0]
    assert str(checkout["uses"]).startswith("actions/checkout@"), checkout
    assert checkout["with"]["persist-credentials"] is False, checkout
    assert _job()["permissions"] == {"contents": "read"}, _job()["permissions"]


def test_the_job_sets_up_rust_with_the_mold_linker() -> None:
    """A setup-rust step must pass the build standard's install-mold input."""
    rust = [
        step
        for step in _steps(_job())
        if "setup-rust@" in str(step.get("uses", ""))
    ]
    assert len(rust) == 1, rust
    assert rust[0]["with"]["install-mold"] == "true", rust[0]


def test_diagnostics_upload_runs_always_from_the_make_target_path() -> None:
    """Bounded diagnostics upload on success or failure from the generated path."""
    step = _step_named(UPLOAD_NAME)
    assert step.get("if") == "always()", step
    assert str(step["uses"]).startswith("actions/upload-artifact@"), step
    assert step["with"]["path"] == DIAGNOSTICS_PATH, step
    assert step["with"]["if-no-files-found"] == "ignore", step


def test_makefile_declares_the_packaged_consumer_target() -> None:
    """The target runs the qualification script and is marked phony."""
    makefile = MAKEFILE_PATH.read_text(encoding="utf-8")
    assert "\ntest-packaged-consumer:" in makefile, "Makefile lacks the target"
    result = subprocess.run(
        ["make", "--no-print-directory", "-n", "test-packaged-consumer", "PYTHON=python3"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    )
    script = str(ROOT / "scripts/test_packaged_consumer.py")
    assert any(
        shlex.split(line.split("python3 ", 1)[1])[:1] == [script]
        for line in result.stdout.splitlines() if "python3 " in line
    ), result.stdout
    declared = re.findall(r"^\.PHONY:((?:.*\\\n)*.*)$", makefile, re.MULTILINE)
    names = " ".join(declared).replace("\\\n", " ").split()
    assert "test-packaged-consumer" in names, (
        "test-packaged-consumer must be declared phony"
    )


def test_fixture_directory_is_excluded_from_the_package() -> None:
    """The downstream fixtures stay outside the published archive."""
    manifest = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
    assert '"tests/packaged_consumer"' in manifest, manifest

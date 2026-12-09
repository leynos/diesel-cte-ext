"""Contract tests for the feature-isolation workflow job.

The job proves the published feature wiring with downstream fixtures. These
tests pin the parts of its declarative configuration whose loss would only
surface as a broken or unrepresentative gate: the Make target it runs and the
credential-free checkout the rest of the workflow uses.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
JOB_NAME = "feature-isolation"
STEP_NAME = "Test feature isolation"


def _job() -> dict[str, object]:
    """Return the feature-isolation job of the CI workflow."""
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


def test_the_job_runs_the_feature_isolation_target() -> None:
    """The gate runs the same Make target as the developer workflow."""
    step = _step_named(STEP_NAME)
    assert step["run"] == "make test-feature-isolation", step


def test_the_job_checks_out_without_credentials() -> None:
    """The checkout stores no token, matching the least-privilege policy."""
    steps = _steps(_job())
    checkout = steps[0]
    assert str(checkout["uses"]).startswith("actions/checkout@"), checkout
    assert checkout["with"]["persist-credentials"] is False, checkout
    assert _job()["permissions"] == {"contents": "read"}, _job()["permissions"]
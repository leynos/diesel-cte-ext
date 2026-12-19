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
    checkout_with = checkout.get("with")
    assert isinstance(checkout_with, dict), "checkout must pass with:"
    assert checkout_with.get("persist-credentials") is False, checkout_with
    assert _job()["permissions"] == {"contents": "read"}, _job()["permissions"]


def test_the_job_uses_the_verified_pgtestkit_host_image() -> None:
    """The job shares the postgres-tests lane's verified Ubuntu 24.04 image."""
    assert _job()["runs-on"] == "ubuntu-24.04", _job()["runs-on"]


def test_the_job_installs_the_postgresql_runtime_packages() -> None:
    """libxml2 and libgssapi-krb5-2 are required by the prebuilt PostgreSQL."""
    step = _step_named("Install PostgreSQL runtime and timezone packages")
    run = str(step.get("run", ""))
    assert "apt-get install" in run, run
    for package in ("tzdata", "libxml2", "libgssapi-krb5-2"):
        assert package in run, (package, run)


def test_the_job_sets_tzdir_and_a_token_for_the_release_lookup() -> None:
    """Embedded PostgreSQL needs host tzdata and an authenticated release lookup."""
    env = _step_named(STEP_NAME).get("env")
    assert isinstance(env, dict), "Test feature isolation must set env"
    assert env.get("TZDIR") == "/usr/share/zoneinfo", env
    assert env.get("GITHUB_TOKEN") == "${{ github.token }}", env


def test_the_job_leaves_cache_writes_to_build_test() -> None:
    """The lane compiles with mold and does not race for the cache key."""
    setup = _step_named("Setup Rust")
    setup_with = setup.get("with")
    assert isinstance(setup_with, dict), "Setup Rust must pass with:"
    assert setup_with.get("install-mold") == "true", setup_with
    assert setup_with.get("save-cache") == "false", setup_with
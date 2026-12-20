"""Contract tests for the pull-request PostgreSQL integration lane.

The coverage lane runs under ``cargo llvm-cov``, which sets ``cfg(coverage)``
and compiles ``tests/postgres_recursive.rs`` to zero tests. The
``postgres-tests`` job in ``ci.yml`` exists so real PostgreSQL tests run on
pull requests. These tests pin that job's wiring so a later workflow edit
cannot silently drop the lane, route it back through coverage, or lose the
worker and timezone setup it needs.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

from itertools import takewhile
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
MAKEFILE_PATH = ROOT / "Makefile"


def _ci() -> dict[str, Any]:
    """Return the parsed CI workflow."""
    workflow = yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict), "ci.yml must parse to a mapping"
    return workflow


def _postgres_job() -> dict[str, Any]:
    """Return the ``postgres-tests`` job mapping."""
    jobs = _ci().get("jobs")
    assert isinstance(jobs, dict), "ci.yml must declare a jobs mapping"
    job = jobs.get("postgres-tests")
    assert isinstance(job, dict), "ci.yml must define a postgres-tests job"
    return job


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the job's steps as a list of mappings."""
    steps = job.get("steps")
    assert isinstance(steps, list), "the postgres-tests job must declare steps"
    return [step for step in steps if isinstance(step, dict)]


def _named_step(job: dict[str, Any], name: str) -> dict[str, Any]:
    """Return the single step with the given name."""
    matching = [step for step in _steps(job) if step.get("name") == name]
    assert len(matching) == 1, f"expected one step named {name!r}, got {matching!r}"
    return matching[0]


def _runs_make_postgres_test(commands: list[str]) -> bool:
    """Return whether *commands* contain an exact `make test-postgres` line."""
    return any(
        line.strip() == "make test-postgres"
        for command in commands
        for line in command.splitlines()
    )


def test_lane_runs_postgres_tests_outside_coverage() -> None:
    """The job invokes the dedicated Make target and never generate-coverage."""
    job = _postgres_job()
    commands = [str(step["run"]) for step in _steps(job) if "run" in step]
    assert _runs_make_postgres_test(commands), (
        f"postgres-tests must run `make test-postgres`, got {commands!r}"
    )
    uses = [step.get("uses") for step in _steps(job)]
    assert not any(
        isinstance(action, str) and "generate-coverage@" in action for action in uses
    ), "postgres-tests must not run under the coverage action, which sets cfg(coverage)"


def test_postgres_command_check_rejects_non_executing_commands() -> None:
    """Substring, dry-run and commented invocations must not satisfy the lane."""
    assert _runs_make_postgres_test(["make test-postgres"]), (
        "the exact make test-postgres command must satisfy the lane predicate"
    )
    rejected = [
        "make test-postgres --dry-run",
        "echo make test-postgres",
        "true # make test-postgres",
    ]
    for command in rejected:
        assert not _runs_make_postgres_test([command]), (
            f"command {command!r} must not satisfy the lane predicate"
        )


def test_lane_prepares_the_worker_with_a_read_only_token() -> None:
    """The worker step uses the repository token only for the release lookup."""
    job = _postgres_job()
    assert job.get("runs-on") == "ubuntu-24.04", (
        "postgres-tests must pin ubuntu-24.04, the image the pgtestkit users' "
        f"guide verifies, got {job.get('runs-on')!r}"
    )
    assert job.get("permissions") == {"contents": "read"}, (
        f"postgres-tests permissions must be contents: read, got {job.get('permissions')!r}"
    )
    checkout = _steps(job)[0]
    checkout_uses = checkout.get("uses")
    assert isinstance(checkout_uses, str) and checkout_uses.startswith(
        "actions/checkout@"
    ), checkout
    checkout_with = checkout.get("with")
    assert isinstance(checkout_with, dict), "checkout must pass with:"
    assert checkout_with.get("persist-credentials") is False, checkout_with

    prepare = _named_step(job, "Prepare pg_worker")
    assert prepare.get("run") == "make prepare-pg-worker", prepare
    env = prepare.get("env")
    assert isinstance(env, dict), "Prepare pg_worker must set GITHUB_TOKEN"
    assert env.get("GITHUB_TOKEN") == "${{ github.token }}", env


def test_lane_installs_tzdata_and_sets_tzdir_and_token() -> None:
    """Embedded PostgreSQL needs host tzdata and an authenticated release lookup."""
    job = _postgres_job()
    packages = _named_step(job, "Install PostgreSQL runtime and timezone packages")
    packages_run = str(packages.get("run", ""))
    assert "apt-get install" in packages_run and "tzdata" in packages_run, packages_run
    assert "libxml2" in packages_run and "libgssapi-krb5-2" in packages_run, packages_run

    tests = _named_step(job, "Run PostgreSQL integration tests")
    env = tests.get("env")
    assert isinstance(env, dict), "the PostgreSQL test step must set TZDIR and GITHUB_TOKEN"
    assert env.get("TZDIR") == "/usr/share/zoneinfo", env
    assert env.get("GITHUB_TOKEN") == "${{ github.token }}", env


def test_lane_sets_up_rust_with_mold_and_does_not_own_the_cache() -> None:
    """The lane compiles with the repository linker and leaves cache writes to build-test."""
    setup = _named_step(_postgres_job(), "Setup Rust")
    setup_with = setup.get("with")
    assert isinstance(setup_with, dict), "Setup Rust must pass with:"
    assert setup_with.get("install-mold") == "true", setup_with
    assert setup_with.get("save-cache") == "false", setup_with


def _make_target_block(target: str) -> str:
    """Return the Makefile rule lines for *target*, including its recipe."""
    lines = MAKEFILE_PATH.read_text(encoding="utf-8").splitlines()
    start = next(
        (index for index, line in enumerate(lines) if line.startswith(f"{target}:")),
        None,
    )
    assert start is not None, f"Makefile must define a {target} target"
    recipe = list(takewhile(lambda line: line.startswith("\t"), lines[start + 1 :]))
    return "\n".join([lines[start], *recipe])


def test_make_target_runs_the_postgres_test_against_all_features() -> None:
    """The target selects the postgres integration test with all features enabled."""
    block = _make_target_block("test-postgres")
    header, _, recipe = block.partition("\n")
    prerequisites = header.split(":", 1)[1].split("##", 1)[0].split()
    assert "prepare-pg-worker" in prerequisites, (
        "test-postgres must depend on prepare-pg-worker, got "
        f"{prerequisites!r} from header {header!r}"
    )
    assert "--all-features --test postgres_recursive" in recipe, (
        "test-postgres must run the postgres_recursive test with --all-features, "
        f"got recipe {recipe!r}"
    )

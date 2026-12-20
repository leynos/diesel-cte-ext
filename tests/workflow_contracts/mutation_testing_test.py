"""Contract tests for the mutation-testing caller workflow.

The reusable workflow lives in ``leynos/shared-actions``; diesel-cte-ext's
caller is declarative configuration plus a shell ``setup-commands`` snippet.
These tests parse the caller with PyYAML, pin the contract it must uphold, and
execute the snippet against fixture lockfiles so drift in permissions, pins,
scaffolding exclusions or worker version selection fails CI on the pull request.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import yaml

WORKFLOW_PATH = (
    Path(__file__).resolve().parents[2] / ".github" / "workflows" / "mutation-testing.yml"
)

#: The exact caller configuration: exclude the unit-test scaffolding
#: module (survivors there are noise), mirror the repository's
#: canonical test baseline (`make test` runs --all-features), and install
#: the `pg_worker` matching the locked `pgtestkit` release for every
#: cluster lifecycle. Every other input keeps the reusable workflow's
#: default.
EXPECTED_WITH = {
    # .cargo/config.toml links with mold on Linux; the reusable workflow installs it.
    "install-mold": "true",
    "exclude-globs": "src/test_support.rs",
    "extra-args": "--all-features",
    "setup-commands": (
        'pgtestkit_versions="$(sed -n \'/^name = "pgtestkit"$/{n;s/^version = "\\(.*\\)"$/\\1/p;}\' Cargo.lock)"\n'
        'test -n "${pgtestkit_versions}"\n'
        'pgtestkit_version_list="$(printf \'%s\' "${pgtestkit_versions}" | tr \'\\n\' \' \')"\n'
        'pgtestkit_version="${pgtestkit_version_list% }"\n'
        'case "${pgtestkit_version}" in\n'
        '  *" "*) printf \'multiple pgtestkit versions in Cargo.lock: %s\\n\' "${pgtestkit_version}" >&2; exit 1 ;;\n'
        'esac\n'
        'cargo binstall --no-confirm --strategies crate-meta-data "pgtestkit@=${pgtestkit_version}"\n'
        'test "$(pgtestkit --version)" = "pgtestkit ${pgtestkit_version}"\n'
    ),
}


USES_RE = re.compile(
    r"^leynos/shared-actions/.github/workflows/mutation-cargo\.yml@[0-9A-Fa-f]{40}$"
)


def _load() -> dict[str, object]:
    """Parse the workflow file."""
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _triggers(workflow: dict[str, object]) -> dict[str, object]:
    """Return the ``on:`` mapping (PyYAML parses the bare key as True)."""
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict), "the workflow must declare an on: mapping"
    return triggers


def _mutation_job(workflow: dict[str, object]) -> dict[str, object]:
    """Return the single calling job."""
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict), "the workflow must declare a jobs mapping"
    assert jobs, "the workflow must declare at least one job"
    assert list(jobs) == ["mutation"], (
        f"expected a single job named 'mutation', found {sorted(jobs)}"
    )
    return jobs["mutation"]


def test_job_permissions_are_exactly_least_privilege() -> None:
    """The job grants contents: read and id-token: write, nothing broader."""
    permissions = _mutation_job(_load()).get("permissions")
    assert permissions == {"contents": "read", "id-token": "write"}, (
        "jobs.mutation.permissions must be exactly "
        f"{{'contents': 'read', 'id-token': 'write'}}, got {permissions!r}"
    )


def test_workflow_default_permissions_are_empty() -> None:
    """The workflow-level default token scope is empty."""
    workflow = _load()
    assert workflow.get("permissions") == {}, (
        f"top-level permissions must be an empty mapping, got "
        f"{workflow.get('permissions')!r}"
    )


def test_concurrency_serializes_per_ref_without_cancelling() -> None:
    """Runs queue per ref instead of cancelling one another."""
    concurrency = _load().get("concurrency")
    assert isinstance(concurrency, dict), "the workflow must declare concurrency"
    assert concurrency.get("group") == "mutation-testing-${{ github.ref }}", (
        f"concurrency.group must key on the triggering ref, got "
        f"{concurrency.get('group')!r}"
    )
    assert concurrency.get("cancel-in-progress") is False, (
        f"concurrency.cancel-in-progress must be false, got "
        f"{concurrency.get('cancel-in-progress')!r}"
    )


def test_triggers_keep_schedule_and_plain_dispatch() -> None:
    """The daily schedule stays; dispatch has no legacy branch input."""
    triggers = _triggers(_load())
    schedule = triggers.get("schedule")
    assert schedule == [{"cron": "35 9 * * *"}], (
        f"on.schedule must be the daily 09:35 UTC cron, got {schedule!r}"
    )
    assert "workflow_dispatch" in triggers, "on.workflow_dispatch is missing"
    dispatch = triggers.get("workflow_dispatch")
    assert dispatch is None or isinstance(dispatch, dict), dispatch
    inputs = dispatch.get("inputs") if dispatch else {}
    assert isinstance(inputs, dict), inputs
    assert "branch" not in inputs, (
        "on.workflow_dispatch must not declare a branch input; the Actions "
        "run-workflow control selects the ref"
    )


def test_mutation_job_uses_a_pinned_shared_workflow() -> None:
    """The reusable workflow reference keeps a full commit-SHA pin."""
    uses = _mutation_job(_load()).get("uses")
    assert isinstance(uses, str), "jobs.mutation.uses must be a string"
    assert USES_RE.fullmatch(uses), (
        "jobs.mutation.uses must reference mutation-cargo.yml at a "
        f"40-character commit SHA, got {uses!r}"
    )


def test_with_block_carries_the_caller_configuration() -> None:
    """The caller passes exactly the scaffolding exclusion and feature args."""
    with_block = _mutation_job(_load()).get("with")
    assert isinstance(with_block, dict), "jobs.mutation.with is missing"
    assert with_block == EXPECTED_WITH, (
        f"jobs.mutation.with must be exactly {EXPECTED_WITH!r} (scaffolding "
        f"exclusion plus the --all-features baseline; all other inputs keep "
        f"the shared workflow's defaults), got {with_block!r}"
    )


_STUB_CARGO = """#!/bin/sh
printf 'cargo %s\\n' "$*" >> "$STUB_LOG"
"""

_STUB_PGTESTKIT = """#!/bin/sh
printf 'pgtestkit %s\\n' "${STUB_PGTESTKIT_VERSION:-0.9.0}"
"""


def _setup_commands() -> str:
    """Return the executable setup-commands snippet from the workflow."""
    with_block = _mutation_job(_load()).get("with")
    assert isinstance(with_block, dict), "jobs.mutation.with must be a mapping"
    script = with_block.get("setup-commands")
    assert isinstance(script, str) and script, "setup-commands must be a non-empty string"
    return script


def _write_lock(root: Path, versions: list[str]) -> None:
    """Write a fixture ``Cargo.lock`` with the given pgtestkit versions."""
    lines = ["version = 4", ""]
    for version in versions:
        lines.extend(
            ["[[package]]", 'name = "pgtestkit"', f'version = "{version}"', ""]
        )
    (root / "Cargo.lock").write_text("\n".join(lines), encoding="utf-8")


def _run_setup(
    tmp_path: Path, versions: list[str], installed_version: str = "0.9.0"
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Execute the workflow setup-commands snippet over fixture versions."""
    _write_lock(tmp_path, versions)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, script in (("cargo", _STUB_CARGO), ("pgtestkit", _STUB_PGTESTKIT)):
        stub = bin_dir / name
        stub.write_text(script, encoding="utf-8")
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    log = tmp_path / "calls.log"
    log.touch()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "STUB_PGTESTKIT_VERSION": installed_version,
    }
    result = subprocess.run(  # noqa: S603 - fixed argv, a test-controlled script
        ["bash", "-euo", "pipefail", "-c", _setup_commands()],  # noqa: S607
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return result, log.read_text(encoding="utf-8").splitlines()


def test_setup_commands_install_and_verify_the_locked_pgtestkit(
    tmp_path: Path,
) -> None:
    """One locked version is installed with the archive strategy and checked."""
    result, calls = _run_setup(tmp_path, ["0.9.0"])

    assert result.returncode == 0, f"setup-commands failed: {result.stderr}"
    assert calls == [
        "cargo binstall --no-confirm --strategies crate-meta-data pgtestkit@=0.9.0"
    ], calls


def test_setup_commands_reject_missing_pgtestkit_in_lockfile(tmp_path: Path) -> None:
    """A lockfile with no pgtestkit entry fails before cargo binstall."""
    result, calls = _run_setup(tmp_path, [])

    assert result.returncode != 0, "setup-commands must reject a missing pgtestkit entry"
    assert calls == [], f"no cargo command may run, got {calls!r}"


def test_setup_commands_reject_multiple_pgtestkit_versions(tmp_path: Path) -> None:
    """A lockfile resolving more than one pgtestkit version fails before install."""
    result, calls = _run_setup(tmp_path, ["0.9.0", "0.8.0"])

    assert result.returncode != 0, "setup-commands must reject multiple pgtestkit versions"
    assert "multiple pgtestkit versions in Cargo.lock: 0.9.0 0.8.0" in result.stderr, (
        f"expected multiple-version diagnostic, got {result.stderr!r}"
    )
    assert calls == [], f"no cargo command may run, got {calls!r}"


def test_setup_commands_reject_installed_version_mismatch(tmp_path: Path) -> None:
    """The installed pgtestkit version must match the locked version."""
    result, calls = _run_setup(tmp_path, ["0.9.0"], installed_version="0.8.0")

    assert result.returncode != 0, (
        "setup-commands must reject an installed pgtestkit version mismatch"
    )
    assert calls == [
        "cargo binstall --no-confirm --strategies crate-meta-data pgtestkit@=0.9.0"
    ], calls

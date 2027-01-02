"""Contract tests for the packaged-consumer qualification job.

The ``packaged-consumer`` job packages the exact candidate archive and runs
fresh resolver-2 consumers against it. These tests pin the declarative parts
whose loss would turn the gate into something unrepresentative: the Make
target it runs, the credential-free checkout, the linker setup required by the
build standard, and the always-run bounded diagnostics upload.

Run via ``make test-workflow-contracts``.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
MAKEFILE_PATH = ROOT / "Makefile"
JOB_NAME = "packaged-consumer"
STEP_NAME = "Test packaged consumers"
UPLOAD_NAME = "Upload packaged consumer diagnostics"
DIAGNOSTICS_PATH = "target/packaged-consumer/diagnostics"
SERVICE_NAME = "postgres"
POSTGRES_URL_VARIABLE = "PACKAGED_CONSUMER_POSTGRES_URL"


def _workflow() -> dict[str, object]:
    """Return the parsed CI workflow mapping."""
    workflow = yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict), "ci.yml must be a mapping"
    return workflow


def _job() -> dict[str, object]:
    """Return the packaged-consumer job of the CI workflow."""
    jobs = _workflow()["jobs"]
    assert isinstance(jobs, dict), "ci.yml must define jobs"
    job = jobs[JOB_NAME]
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


def test_the_job_provisions_a_health_checked_postgresql_service() -> None:
    """The two PostgreSQL fixtures need a disposable, healthy server."""
    services = _job().get("services")
    assert isinstance(services, dict), "packaged-consumer must declare services"
    service = services.get(SERVICE_NAME)
    assert isinstance(service, dict), f"missing {SERVICE_NAME} service: {services}"
    image = service.get("image")
    assert isinstance(image, str), service
    assert image.startswith("postgres:17-alpine@sha256:"), (
        "the PostgreSQL service must be pinned by image digest"
    )
    options = service.get("options")
    assert isinstance(options, str), "the service must define health options"
    assert "--health-cmd" in options and "pg_isready" in options, options
    assert "--health-retries" in options, options
    env = service.get("env")
    assert isinstance(env, dict), service
    for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        assert env.get(key), f"the service must define {key}"
    ports = service.get("ports")
    assert ports == ["5432:5432"], ports


def _service_contract() -> tuple[dict[str, str], int]:
    """Return the PostgreSQL service environment and published host port."""
    services = _job().get("services")
    assert isinstance(services, dict), "packaged-consumer must declare services"
    service = services.get(SERVICE_NAME)
    assert isinstance(service, dict), f"missing {SERVICE_NAME} service: {services}"
    env = service.get("env")
    assert isinstance(env, dict), service
    ports = service.get("ports")
    assert isinstance(ports, list) and len(ports) == 1, ports
    host_port, container_port = str(ports[0]).split(":", 1)
    assert container_port == "5432", ports
    return env, int(host_port)


def test_the_job_passes_the_service_url_only_to_the_test_step() -> None:
    """The PostgreSQL URL matches the service and is not a job variable."""
    job = _job()
    workflow_env = _workflow().get("env")
    assert not isinstance(workflow_env, dict) or POSTGRES_URL_VARIABLE not in workflow_env, (
        "the PostgreSQL URL must not be set at workflow level"
    )
    job_env = job.get("env")
    assert isinstance(job_env, dict), job_env
    assert POSTGRES_URL_VARIABLE not in job_env, job_env
    env = _step_named(STEP_NAME).get("env")
    assert isinstance(env, dict), f"{STEP_NAME} must set env"
    url = env.get(POSTGRES_URL_VARIABLE)
    assert isinstance(url, str), url
    parsed = urlsplit(url)
    service_env, host_port = _service_contract()
    assert parsed.scheme == "postgresql", url
    assert parsed.hostname == "127.0.0.1", url
    assert parsed.port == host_port, (url, host_port)
    assert parsed.username == service_env["POSTGRES_USER"], url
    assert parsed.password == service_env["POSTGRES_PASSWORD"], url
    assert parsed.path == "/" + str(service_env["POSTGRES_DB"]), url


def test_the_upload_step_never_exports_the_database_url() -> None:
    """Retained diagnostics must not receive the service credentials."""
    upload = _step_named(UPLOAD_NAME)
    env = upload.get("env")
    assert not isinstance(env, dict) or POSTGRES_URL_VARIABLE not in env, upload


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
    assert "\nexport PACKAGED_CONSUMER_POSTGRES_URL\n" in makefile, (
        "the Make target must export the PostgreSQL URL as environment data"
    )
    assert 'PACKAGED_CONSUMER_POSTGRES_URL="$(PACKAGED_CONSUMER_POSTGRES_URL)"' not in (
        makefile
    ), "the recipe must not interpolate the URL into shell source"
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


@pytest.mark.parametrize(
    ("url", "as_override"),
    [
        ("postgresql://user:pa$word@127.0.0.1:5432/db", False),
        ("postgresql://user:pa$word$(X)@127.0.0.1:5432/db", True),
    ],
    ids=["environment", "command-line"],
)
def test_make_target_preserves_literal_dollars_in_postgres_url(
    tmp_path: Path, url: str, as_override: bool
) -> None:
    """The Make target exports the URL as data from either Make source.

    Parameters
    ----------
    tmp_path : Path
        Temporary directory for the stub qualification script.
    url : str
        PostgreSQL URL containing literal dollar sequences.
    as_override : bool
        Whether to pass the URL as a command-line assignment.
    """
    stub = tmp_path / "stub.py"
    stub.write_text(
        "import os\nprint(os.environ.get('PACKAGED_CONSUMER_POSTGRES_URL'))\n"
    )
    environment = dict(os.environ)
    command = [
        "make",
        "--no-print-directory",
        "--silent",
        "test-packaged-consumer",
        f"PYTHON={sys.executable}",
        f"PACKAGED_CONSUMER_SCRIPT={stub}",
        f"PACKAGED_CONSUMER_DIAGNOSTICS={tmp_path / 'diagnostics'}",
        "CARGO=true",
    ]
    if as_override:
        environment.pop(POSTGRES_URL_VARIABLE, None)
        command.append(f"{POSTGRES_URL_VARIABLE}={url}")
    else:
        environment[POSTGRES_URL_VARIABLE] = url
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == url, result.stdout


def test_fixture_directory_is_excluded_from_the_package() -> None:
    """The downstream fixtures stay outside the published archive."""
    manifest = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
    assert '"tests/packaged_consumer"' in manifest, manifest


def test_the_five_fixture_templates_are_unlocked_and_exact() -> None:
    """Every packaged fixture pins the final archive and carries no lockfile."""
    import tomllib

    fixtures = ROOT / "tests" / "packaged_consumer"
    names = [
        "sqlite-baseline",
        "sqlite-bundled",
        "postgres-baseline",
        "sqlite-async",
        "postgres-async",
    ]
    directories = sorted(path.name for path in fixtures.iterdir() if path.is_dir())
    assert directories == sorted(names), directories
    for name in names:
        directory = fixtures / name
        assert not (directory / "Cargo.lock").exists(), f"{name} must be unlocked"
        manifest = tomllib.loads((directory / "Cargo.toml").read_text(encoding="utf-8"))
        dependency = manifest["dependencies"]["diesel-cte-ext"]
        assert dependency["version"] == "=0.4.0", (name, dependency)
        assert dependency["default-features"] is False, (name, dependency)
        expected = {name.split("-")[0]}
        if name.endswith("-async"):
            expected.add("async")
            assert manifest["dependencies"]["diesel-async"] == {
                "version": "0.10",
                "default-features": False,
            }, (name, manifest["dependencies"]["diesel-async"])
            assert "tokio" in manifest["dependencies"], name
        assert set(dependency["features"]) == expected, (name, dependency)

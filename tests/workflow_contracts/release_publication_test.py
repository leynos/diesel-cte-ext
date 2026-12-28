"""Exercise candidate identity, safe recovery, and workflow credential boundaries.

Follow local workflow calls from PR triggers to check permission boundaries
and test the release_registry recovery decisions. These checks complement the
CLI suite by verifying which operations GitHub Actions can actually invoke.
"""

from __future__ import annotations

import io
import json
import sys
import tarfile
from pathlib import Path
from typing import Any
from urllib.error import HTTPError

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/release"))
import release_artifact as artifact
import release_registry as registry
from release_http_fakes import RegistryHTTP, version_metadata


def workflow(name: str) -> dict[str, Any]:
    """Parse workflow structure without treating the YAML on key as a boolean."""
    return yaml.load(
        (ROOT / ".github/workflows" / name).read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )


def test_release_triggers() -> None:
    """Publication accepts tags while PRs call the reusable rehearsal."""
    publish = workflow("release.yml")
    package = workflow("release-package.yml")
    dry = workflow("release-dry-run.yml")
    assert set(publish["on"]) == {"push"}, "publication must have only the push trigger"
    assert publish["on"]["push"] == {"tags": ["v*.*.*"]}, "publication must be tag-only"
    assert set(package["on"]) == {"workflow_call"}, "packaging must be reusable only"
    assert set(dry["on"]) == {"pull_request"}, (
        "PR rehearsal must use unprivileged PR trigger"
    )


@pytest.mark.parametrize("name", ["release-package.yml", "release-dry-run.yml"])
def test_rehearsal_permissions(name: str) -> None:
    """Every rehearsal job has read-only access and no protected environment."""
    spec = workflow(name)
    assert spec["permissions"] == {}, (
        "read-only workflow must default to no permissions"
    )
    for job in spec["jobs"].values():
        assert job["permissions"] == {"contents": "read"}, (
            "rehearsal must only read contents"
        )
        assert "environment" not in job, (
            "PR jobs must never enter a protected environment"
        )
    assert set(spec["jobs"]) == {"package"}, (
        "rehearsal must have exactly the packaging job"
    )
    assert_rehearsal_shape(name, spec["jobs"]["package"])


def assert_rehearsal_shape(name: str, job: dict[str, Any]) -> None:
    """Require the intended local call or the complete read-only package pipeline."""
    if name == "release-dry-run.yml":
        assert job == {
            "permissions": {"contents": "read"},
            "uses": "./.github/workflows/release-package.yml",
        }, "PR rehearsal must call only local packaging"
        return
    assert "uses" not in job, "packaging must execute the qualified pipeline"
    assert [step.get("name", "checkout") for step in job["steps"]] == [
        "checkout",
        "Check the diesel-cte-ext manifest",
        "Setup Rust",
        "Setup uv",
        "Package the crate",
        "Record the candidate",
        "Survey crates.io",
        "Rehearse the publication with lading",
        "Retain the candidate",
    ], "packaging steps must retain their qualification and rehearsal order"


def test_upload_prerequisites() -> None:
    """Upload requires the protected environment, OIDC, main, and a candidate."""
    publish = workflow("release.yml")
    job = publish["jobs"]["publish-crates-io"]
    assert set(job["needs"]) == {"package", "require-main"}, (
        "upload needs qualified candidate and main"
    )
    assert job["environment"] == "crates-io", (
        "upload must use protected crates.io environment"
    )
    assert job["permissions"] == {"contents": "read", "id-token": "write"}, (
        "upload must use OIDC"
    )
    assert job["if"] == "needs.package.outputs.action == 'publish'", (
        "already published candidate must skip upload"
    )
    main = publish["jobs"]["require-main"]["steps"]
    assert any(
        'git merge-base --is-ancestor "$GITHUB_SHA" origin/main' in s.get("run", "")
        for s in main
    ), (
        "Expected any(('git merge-base --is-ancestor '$GITHUB_SHA' origin/main' in s.get('run', '') for s in main))"
    )


def test_upload_token_timing() -> None:
    """Tools and reproduced bytes must be ready before exchanging a token."""
    job = workflow("release.yml")["jobs"]["publish-crates-io"]
    steps = job["steps"]
    auth = next(i for i, s in enumerate(steps) if s.get("id") == "auth")
    checked = next(
        i for i, s in enumerate(steps) if s.get("name") == "Reproduce the candidate"
    )
    installed = next(
        i for i, s in enumerate(steps) if s.get("name") == "Install the release tool"
    )
    assert checked < auth and installed < auth, (
        "bytes and tools must be ready before token exchange"
    )
    assert steps[-1]["env"] == {
        "CARGO_REGISTRY_TOKEN": "${{ steps.auth.outputs.token }}"
    }, (
        "Expected steps[-1]['env'] == {'CARGO_REGISTRY_TOKEN': '${{ steps.auth.outputs.token }}'}"
    )


def test_announcement_and_token_permissions() -> None:
    """Announcement depends on verification and OIDC belongs only to upload."""
    publish = workflow("release.yml")
    assert publish["jobs"]["github-release"]["needs"] == [
        "package",
        "verify-crates-io",
    ], (
        "Expected publish['jobs']['github-release']['needs'] == ['package', 'verify-crates-io']"
    )
    for name, other in publish["jobs"].items():
        if name != "publish-crates-io":
            assert "id-token" not in other["permissions"], (
                "only upload may mint a token"
            )
    assert "verify-crates-io" in publish["jobs"], (
        "publication needs registry verification"
    )


@pytest.mark.parametrize(
    "corruption",
    [
        ("commit", "../bad", "invalid candidate commit"),
        ("version", "../bad", "invalid candidate version"),
        ("tag", "v0.3.0", "tag does not match candidate version"),
        ("sha256", "bad", "invalid candidate digest"),
        ("name", "other", "candidate names another crate"),
    ],
)
def test_invalid_identity(
    tmp_path: Path, candidate: dict[str, str], corruption: tuple[str, str, str]
) -> None:
    """Reject corrupt identities before path construction or release effects.

    Parameters
    ----------
    tmp_path : Path
        Directory for the serialized candidate record.
    candidate : dict[str, str]
        Valid baseline checked before corruption.
    corruption : tuple[str, str, str]
        Field to corrupt, invalid value and expected diagnostic.
    """
    field, value, reason = corruption
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(candidate), encoding="utf-8")
    assert artifact.read_candidate(path) == candidate, "the baseline must qualify"
    candidate[field] = value
    path.write_text(json.dumps(candidate), encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        artifact.read_candidate(path)


def test_recovery(candidate: dict[str, str]) -> None:
    """Only identical published bytes permit interrupted release recovery."""
    assert registry.publication_action(candidate, None) == "publish", (
        "Expected registry.publication_action(candidate, None) == 'publish'"
    )
    assert registry.publication_action(candidate, candidate["sha256"]) == "skip", (
        "Expected registry.publication_action(candidate, candidate['sha256']) == 'skip'"
    )
    with pytest.raises(ValueError, match="different bytes"):
        registry.publication_action(candidate, "c" * 64)
    candidate["tag"] = ""
    assert registry.publication_action(candidate, "c" * 64) == "skip", (
        "Expected registry.publication_action(candidate, 'c' * 64) == 'skip'"
    )


def test_archive_vcs_and_manifest(tmp_path: Path, candidate: dict[str, str]) -> None:
    """Read archive members and reject a different source commit."""
    version = candidate["version"]
    path = tmp_path / artifact.filename(candidate)
    with tarfile.open(path, "w:gz") as archive:
        for name, text in [
            ("Cargo.toml", f'[package]\nname="diesel-cte-ext"\nversion="{version}"\n'),
            (
                ".cargo_vcs_info.json",
                json.dumps({"git": {"sha1": candidate["commit"]}}),
            ),
        ]:
            content = text.encode()
            info = tarfile.TarInfo(f"diesel-cte-ext-{version}/{name}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    artifact.inspect_archive(path, candidate["version"], candidate["commit"])
    with pytest.raises(ValueError, match="clean candidate commit"):
        artifact.inspect_archive(path, candidate["version"], "c" * 40)


def test_registry_failure_is_not_absence(candidate: dict[str, str]) -> None:
    """A service failure must stop publication, preserving its HTTP diagnostic."""

    def unavailable(*args: Any, **kwargs: Any) -> None:
        """Simulate a registry outage."""
        raise HTTPError("https://crates.io", 503, "unavailable", {}, None)

    with pytest.raises(HTTPError):
        registry.fetch_registry_checksum(candidate, unavailable)


def test_registry_verifies_download(candidate: dict[str, str]) -> None:
    """Correct metadata alone cannot bless different downloaded bytes."""

    opener = RegistryHTTP(version_metadata(candidate), b"corrupt archive")
    with pytest.raises(ValueError, match="published archive differs"):
        registry.verify(candidate, opener)
    version = candidate["version"]
    assert opener.requests == [
        (f"https://crates.io/api/v1/crates/diesel-cte-ext/{version}", 30),
        (
            f"https://static.crates.io/crates/diesel-cte-ext/diesel-cte-ext-{version}.crate",
            30,
        ),
    ], "verification must check metadata before downloading the same version"


def assert_read_only_call(job: dict[str, Any], name: str) -> None:
    """Reject protected environments and crates.io authentication in a PR job."""
    assert job.get("environment") != "crates-io", (
        f"Expected job.get('environment') != 'crates-io' in workflow {name}"
    )
    assert not any(
        "crates-io-auth-action" in step.get("uses", "") for step in job.get("steps", [])
    ), f"{name} must not authenticate with crates.io"


def local_workflow_calls(spec: dict[str, Any], name: str) -> list[str]:
    """Check each job and return its local reusable workflow dependencies."""
    calls = []
    for job in spec["jobs"].values():
        assert_read_only_call(job, name)
        call = job.get("uses", "")
        if call.startswith("./.github/workflows/"):
            calls.append(Path(call).name)
    return calls


def test_pull_request_call_graph() -> None:
    """Follow local workflow calls from every PR trigger, including indirect calls."""
    directory = ROOT / ".github/workflows"
    specs = {p.name: workflow(p.name) for p in directory.glob("*.y*ml")}
    pending = [
        name
        for name, spec in specs.items()
        if {"pull_request", "pull_request_target"}.intersection(spec["on"])
    ]
    visited = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        pending.extend(local_workflow_calls(specs[name], name))
    assert "release-package.yml" in visited, (
        "PRs must exercise the release packaging workflow"
    )
    assert "release.yml" not in visited, "a PR can reach trusted publication"


def test_qualified_upload_and_verification() -> None:
    """A missing digest or an unverified upload must block announcement."""
    jobs = workflow("release.yml")["jobs"]
    assert (
        jobs["package"]["uses"]
        == workflow("release-dry-run.yml")["jobs"]["package"]["uses"]
    ), "Release and PRs must call the same packaging workflow"
    assert jobs["package"]["with"]["release-tag"] == "${{ github.ref_name }}", (
        "Packaging must use the triggering tag"
    )
    verify = jobs["verify-crates-io"]
    assert set(verify["needs"]) == {"package", "require-main", "publish-crates-io"}, (
        "Verification must wait for packaging, main admission, and upload"
    )
    assert verify["permissions"] == {"contents": "read"}, (
        "Verification must have read-only permissions"
    )
    assert "needs.require-main.result == 'success'" in verify["if"], (
        "Verification requires successful main admission"
    )
    assert (
        "needs.verify-crates-io.result == 'success'" in jobs["github-release"]["if"]
    ), "Announcement requires successful registry verification"
    commands = [s["run"] for s in verify["steps"] if "run" in s]
    assert "release_candidate.py verify" in commands[-2], (
        "Verify registry bytes before the consumer smoke test"
    )
    assert commands[-1] == 'scripts/release/consumer-smoke.sh "$RELEASE_VERSION"', (
        "Smoke test must select the exact release version"
    )
    upload = jobs["publish-crates-io"]["steps"][-1]
    assert (
        upload["run"]
        == 'make publish-crates EXPECTED_DIGESTS="$RUNNER_TEMP/expected-digests"'
    ), "Upload must pass qualified digests to Lading"


def test_release_concurrency() -> None:
    """Serialize each release tag and cancel only superseded PR rehearsals."""
    publish = yaml.safe_load(
        (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    )["concurrency"]
    assert publish["group"] == "release-${{ github.ref }}", (
        "concurrent attempts for the same tag must serialize"
    )
    assert publish["cancel-in-progress"] is False, (
        "a new run must never interrupt a publication"
    )
    dry = workflow("release-dry-run.yml")["concurrency"]
    assert dry["group"] == (
        "${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}"
    ), "rehearsals must be isolated by workflow and pull request"
    assert dry["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}", (
        "only a pull request may cancel a superseded rehearsal"
    )

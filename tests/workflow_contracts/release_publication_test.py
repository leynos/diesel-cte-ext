"""Exercise candidate identity, safe recovery, and workflow credential boundaries."""

import importlib.util
import io
import json
from pathlib import Path
import tarfile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "release_candidate", ROOT / "scripts/release/release_candidate.py"
)
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


def workflow(name):
    """Parse workflow structure without treating the YAML on key as a boolean."""
    return yaml.load(
        (ROOT / ".github/workflows" / name).read_text(), Loader=yaml.BaseLoader
    )


def test_release_triggers():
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
def test_rehearsal_permissions(name):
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
        assert job.get("uses", "").endswith("release-package.yml") or "steps" in job


def test_upload_prerequisites():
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
    assert "outputs.action == 'publish'" in job["if"], (
        "already published candidate must skip upload"
    )
    main = publish["jobs"]["require-main"]["steps"]
    assert any(
        'git merge-base --is-ancestor "$GITHUB_SHA" origin/main' in s.get("run", "")
        for s in main
    )


def test_upload_token_timing():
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
    }


def test_announcement_and_token_permissions():
    """Announcement depends on verification and OIDC belongs only to upload."""
    publish = workflow("release.yml")
    assert publish["jobs"]["github-release"]["needs"] == ["package", "verify-crates-io"]
    for name, other in publish["jobs"].items():
        if name != "publish-crates-io":
            assert "id-token" not in other["permissions"], (
                "only upload may mint a token"
            )
    assert "verify-crates-io" in publish["jobs"], (
        "publication needs registry verification"
    )


@pytest.fixture
def candidate():
    """Return a valid single crate candidate identity."""
    return dict(
        name=release.NAME,
        version="0.4.0-beta1",
        commit="a" * 40,
        tag="v0.4.0-beta1",
        sha256="b" * 64,
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("commit", "../bad"),
        ("version", "../bad"),
        ("tag", "v0.3.0"),
        ("sha256", "bad"),
        ("name", "other"),
    ],
)
def test_invalid_identity(tmp_path, candidate, field, value):
    """Reject corrupt identities before path construction or release effects."""
    candidate[field] = value
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(candidate))
    with pytest.raises(ValueError):
        release.read_candidate(path)


def test_recovery(candidate):
    """Only identical published bytes permit interrupted release recovery."""
    assert release.publication_action(candidate, None) == "publish"
    assert release.publication_action(candidate, candidate["sha256"]) == "skip"
    with pytest.raises(ValueError, match="different bytes"):
        release.publication_action(candidate, "c" * 64)
    candidate["tag"] = ""
    assert release.publication_action(candidate, "c" * 64) == "skip"


@pytest.mark.parametrize(
    "result",
    [
        "unverified",
        "",
        "verified (dry-run publish archive matches)\n- unexpected: verified",
    ],
)
def test_rehearsal_rejects_unqualified_archive(candidate, result):
    """An incomplete or additional summary cannot qualify an archive."""
    with pytest.raises(ValueError):
        release.rehearsal(
            candidate,
            f"Archive checks against expected\n- diesel-cte-ext 0.4.0-beta1: {result}",
        )


def test_rehearsal(candidate):
    """The one verified candidate is accepted."""
    release.rehearsal(
        candidate,
        "Archive checks against expected\n- diesel-cte-ext 0.4.0-beta1: verified (dry-run publish archive matches)",
    )


def test_archive_vcs_and_manifest(tmp_path, candidate):
    """Read archive members and reject a different source commit."""
    path = tmp_path / release.filename(candidate)
    with tarfile.open(path, "w:gz") as archive:
        for name, text in [
            ("Cargo.toml", '[package]\nname="diesel-cte-ext"\nversion="0.4.0-beta1"\n'),
            (
                ".cargo_vcs_info.json",
                json.dumps({"git": {"sha1": candidate["commit"]}}),
            ),
        ]:
            content = text.encode()
            info = tarfile.TarInfo("diesel-cte-ext-0.4.0-beta1/" + name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    release.inspect_archive(path, candidate["version"], candidate["commit"])
    with pytest.raises(ValueError, match="clean candidate commit"):
        release.inspect_archive(path, candidate["version"], "c" * 40)


def test_registry_failure_is_not_absence(candidate):
    """A service failure must stop publication, preserving its HTTP diagnostic."""

    def unavailable(*args, **kwargs):
        """Simulate a registry outage."""
        raise release.HTTPError("https://crates.io", 503, "unavailable", {}, None)

    with pytest.raises(release.HTTPError):
        release.registry_checksum(candidate, unavailable)


def test_registry_verifies_download(candidate):
    """Correct metadata alone cannot bless different downloaded bytes."""

    class Response(io.BytesIO):
        """Provide bounded reads with normal context manager cleanup."""

    def opener(request, **kwargs):
        """Serve matching metadata and a corrupt archive."""
        if request.full_url.startswith("https://crates.io/"):
            return Response(
                json.dumps(
                    {
                        "version": {
                            "crate": release.NAME,
                            "num": candidate["version"],
                            "yanked": False,
                            "checksum": candidate["sha256"],
                        }
                    }
                ).encode()
            )
        return Response(b"corrupt archive")

    with pytest.raises(ValueError, match="published archive differs"):
        release.verify(candidate, opener)


def assert_read_only_call(job, name):
    """Reject protected environments and crates.io authentication in a PR job."""
    assert job.get("environment") != "crates-io", name
    assert not any(
        "crates-io-auth-action" in step.get("uses", "") for step in job.get("steps", [])
    ), name


def local_workflow_calls(spec, name):
    """Check each job and return its local reusable workflow dependencies."""
    calls = []
    for job in spec["jobs"].values():
        assert_read_only_call(job, name)
        call = job.get("uses", "")
        if call.startswith("./.github/workflows/"):
            calls.append(Path(call).name)
    return calls


def test_pull_request_call_graph():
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


def test_qualified_upload_and_verification():
    """A missing digest or an unverified upload must block announcement."""
    jobs = workflow("release.yml")["jobs"]
    assert (
        jobs["package"]["uses"]
        == workflow("release-dry-run.yml")["jobs"]["package"]["uses"]
    )
    assert jobs["package"]["with"]["release-tag"] == "${{ github.ref_name }}"
    verify = jobs["verify-crates-io"]
    assert set(verify["needs"]) == {"package", "require-main", "publish-crates-io"}
    assert verify["permissions"] == {"contents": "read"}
    assert "needs.require-main.result == 'success'" in verify["if"]
    assert "needs.verify-crates-io.result == 'success'" in jobs["github-release"]["if"]
    commands = [s["run"] for s in verify["steps"] if "run" in s]
    assert "release_candidate.py verify" in commands[-2]
    assert commands[-1] == 'scripts/release/consumer-smoke.sh "$RELEASE_VERSION"'
    upload = jobs["publish-crates-io"]["steps"][-1]
    assert (
        upload["run"]
        == 'make publish-crates EXPECTED_DIGESTS="$RUNNER_TEMP/expected-digests"'
    )


def test_lading_refuses_missing_digests():
    """Exercise Make's refusal and inspect the planned command without uploading."""
    import subprocess
    import shlex
    import tomllib

    config = tomllib.loads((ROOT / "lading.toml").read_text())
    assert config["publish"]["order"] == [release.NAME]
    assert ".git" not in config["publish"]["stage_exclude"]
    command = ["make", "--dry-run", "publish-crates"]
    refused = subprocess.run(
        command + ["EXPECTED_DIGESTS="], cwd=ROOT, capture_output=True, text=True
    )
    assert refused.returncode != 0 and "requires EXPECTED_DIGESTS" in refused.stderr
    planned = subprocess.check_output(
        command + ["EXPECTED_DIGESTS=record"], cwd=ROOT, text=True
    )
    args = shlex.split(planned)
    assert "--live" in args and "--forbid-dirty" in args
    assert args[args.index("--expect-digests") + 1] == "record"

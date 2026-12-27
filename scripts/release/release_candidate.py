"""Record and verify the single crate release candidate without credentials.

For example, ``record --candidate target/release/candidate.json
--package-directory target/package --commit <sha>`` retains the archive and
its identity. Lading consumes ``digests`` before it uploads any bytes.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tomllib
from urllib.error import HTTPError
from urllib.request import Request, urlopen

NAME = "diesel-cte-ext"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?")
LIMIT = 32 * 1024 * 1024


def require(condition: bool, reason: str) -> None:
    """Reject a failed release invariant with an actionable diagnostic."""
    if not condition:
        raise ValueError(reason)


def digest(path: Path) -> str:
    """Hash archive bytes, as in ``digest(Path('crate.crate'))``."""
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read_candidate(path: Path) -> dict:
    """Read and validate a candidate record before using its paths or identity."""
    value = json.loads(path.read_text())
    require(isinstance(value, dict), "candidate must be an object")
    require(
        set(value) == {"commit", "tag", "name", "version", "sha256"},
        "candidate has missing or unknown fields",
    )
    require(
        all(isinstance(v, str) for v in value.values()),
        "candidate fields must be strings",
    )
    require(value["name"] == NAME, "candidate names another crate")
    require(bool(VERSION.fullmatch(value["version"])), "invalid candidate version")
    require(
        bool(re.fullmatch(r"[0-9a-f]{40}", value["commit"])), "invalid candidate commit"
    )
    require(
        bool(re.fullmatch(r"[0-9a-f]{64}", value["sha256"])), "invalid candidate digest"
    )
    require(
        value["tag"] in ("", "v" + value["version"]),
        "tag does not match candidate version",
    )
    return value


def filename(candidate: dict) -> str:
    """Return the validated candidate's Cargo archive filename."""
    return f"{NAME}-{candidate['version']}.crate"


def inspect_archive(path: Path, version: str, commit: str) -> None:
    """Require Cargo's normalized manifest and VCS identity inside the archive."""
    prefix = f"{NAME}-{version}/"
    with tarfile.open(path, "r:gz") as archive:

        def read(name: str) -> bytes:
            """Read a bounded regular archive member without extracting paths."""
            member = archive.getmember(prefix + name)
            require(
                member.isfile() and member.size <= LIMIT,
                f"invalid archive member {name}",
            )
            stream = archive.extractfile(member)
            require(stream is not None, f"missing archive member {name}")
            return stream.read(LIMIT + 1)

        manifest = tomllib.loads(read("Cargo.toml").decode())["package"]
        vcs = json.loads(read(".cargo_vcs_info.json"))["git"]
        require(
            manifest["name"] == NAME and manifest["version"] == version,
            "archive package identity differs from manifest",
        )
        require(
            vcs["sha1"] == commit and not vcs.get("dirty", False),
            "archive must identify the clean candidate commit",
        )


def record(args: argparse.Namespace) -> None:
    """Retain the archive beside its record after checking package and tag."""
    package = tomllib.loads(Path("Cargo.toml").read_text())["package"]
    version = package["version"]
    require(
        package["name"] == NAME and bool(VERSION.fullmatch(version)),
        "invalid manifest identity",
    )
    require(args.tag in ("", "v" + version), "release tag differs from package version")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", args.commit)), "invalid commit")
    candidate = dict(
        name=NAME, version=version, commit=args.commit, tag=args.tag, sha256=""
    )
    source = args.package_directory / filename(candidate)
    inspect_archive(source, version, args.commit)
    candidate["sha256"] = digest(source)
    args.candidate.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, args.candidate.parent / source.name)
    args.candidate.write_text(json.dumps(candidate, indent=2) + "\n")


def registry_checksum(candidate: dict, opener=urlopen) -> str | None:
    """Read crates.io metadata. Only a genuine 404 means unpublished."""
    request = Request(
        f"https://crates.io/api/v1/crates/{NAME}/{candidate['version']}",
        headers={"User-Agent": "diesel-cte-ext-release/1"},
    )
    try:
        with opener(request, timeout=30) as response:
            data = response.read(LIMIT + 1)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    require(len(data) <= LIMIT, "registry response exceeds limit")
    metadata = json.loads(data)["version"]
    require(
        metadata.get("crate") == NAME
        and metadata["num"] == candidate["version"]
        and metadata["yanked"] is False,
        "registry version differs or is yanked",
    )
    checksum = metadata["checksum"]
    require(
        isinstance(checksum, str) and bool(re.fullmatch(r"[0-9a-f]{64}", checksum)),
        "invalid registry checksum",
    )
    return checksum


def publication_action(candidate: dict, checksum: str | None) -> str:
    """Choose safe recovery. A tagged conflicting release always fails."""
    if checksum is None:
        return "publish"
    require(
        not candidate["tag"] or checksum == candidate["sha256"],
        "version already published with different bytes; never overwrite it",
    )
    return "skip"


def verify(candidate: dict, opener=urlopen) -> None:
    """Verify registry metadata and the public download against qualified bytes."""
    require(
        registry_checksum(candidate, opener) == candidate["sha256"],
        "registry checksum does not match candidate",
    )
    request = Request(
        f"https://static.crates.io/crates/{NAME}/{filename(candidate)}",
        headers={"User-Agent": "diesel-cte-ext-release/1"},
    )
    with opener(request, timeout=30) as response:
        archive = response.read(LIMIT + 1)
    require(len(archive) <= LIMIT, "registry archive exceeds limit")
    require(
        hashlib.sha256(archive).hexdigest() == candidate["sha256"],
        "published archive differs from qualified candidate",
    )


def rehearsal(candidate: dict, report: str) -> None:
    """Reject missing, duplicate, or unverified Lading archive outcomes."""
    lines = report.splitlines()
    headers = [
        i for i, line in enumerate(lines) if line.startswith("Archive checks against ")
    ]
    require(len(headers) == 1, "expected one Lading archive summary")
    rows = []
    for line in lines[headers[0] + 1 :]:
        if not line.startswith("- "):
            break
        rows.append(line)
    prefix = f"- {NAME} {candidate['version']}: "
    accepted = [
        "verified (dry-run publish archive matches)",
        "already published and identical (skipping cargo publish)",
    ]
    require(
        len(rows) == 1 and rows[0] in [prefix + result for result in accepted],
        "Lading must verify exactly the candidate archive",
    )


def build_parser() -> argparse.ArgumentParser:
    """Describe the commands and paths accepted by the release interface."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["record", "check", "digests", "survey", "verify", "check-rehearsal"],
    )
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--package-directory", type=Path)
    parser.add_argument("--commit")
    parser.add_argument("--tag", default="")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--report", type=Path)
    return parser


def check_candidate(args: argparse.Namespace, candidate: dict) -> None:
    """Compare a freshly packaged archive with the retained candidate."""
    require(
        candidate["commit"] == args.commit and candidate["tag"] == args.tag,
        "candidate commit or tag differs from this run",
    )
    path = args.package_directory / filename(candidate)
    inspect_archive(path, candidate["version"], args.commit)
    require(
        digest(path) == candidate["sha256"], "reproduced archive differs from candidate"
    )


def write_digests(args: argparse.Namespace, candidate: dict) -> None:
    """Write the candidate digest in Lading's expected archive format."""
    args.output.write_text(f"{candidate['sha256']}  {filename(candidate)}\n")


def write_survey(args: argparse.Namespace, candidate: dict) -> None:
    """Record the registry publication decision in the workflow output file."""
    action = publication_action(candidate, registry_checksum(candidate))
    with args.github_output.open("a") as output:
        output.write(f"action={action}\nversion={candidate['version']}\n")


def verify_candidate(args: argparse.Namespace, candidate: dict) -> None:
    """Check retained archive identity before verifying the public registry."""
    require(
        candidate["commit"] == args.commit and candidate["tag"] == args.tag,
        "verification identity differs from this run",
    )
    path = args.candidate.parent / filename(candidate)
    require(
        digest(path) == candidate["sha256"], "retained archive differs from candidate"
    )
    inspect_archive(path, candidate["version"], args.commit)
    verify(candidate)


def check_rehearsal(args: argparse.Namespace, candidate: dict) -> None:
    """Validate the Lading report read from the supplied file."""
    rehearsal(candidate, args.report.read_text())


def execute(args: argparse.Namespace) -> None:
    """Dispatch a parsed command after reading its validated candidate."""
    if args.command == "record":
        record(args)
        return
    handlers = {
        "check": check_candidate,
        "digests": write_digests,
        "survey": write_survey,
        "verify": verify_candidate,
        "check-rehearsal": check_rehearsal,
    }
    handlers[args.command](args, read_candidate(args.candidate))


def main(argv=None) -> int:
    """Execute a release command and return a nonzero result on refusal."""
    args = build_parser().parse_args(argv)
    try:
        execute(args)
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError) as error:
        print(f"release candidate refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

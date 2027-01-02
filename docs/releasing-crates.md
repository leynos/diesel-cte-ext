# Releasing diesel-cte-ext

## Configure the publisher before the first tag

The repository owner must create the GitHub environment `crates-io`, require
reviewer approval and restrict deployments to version tags matching `v*.*.*`.
Exclude branches. Protect tag creation, updates and deletion with a repository
ruleset. A missing environment can be created without protection when a
workflow first references it.

In the crate's trusted publisher settings on crates.io, register GitHub owner
`leynos`, repository `diesel-cte-ext`, workflow `release.yml` and environment
`crates-io`. Confirm that all four fields match before authorizing a release.
Retire any previous long-lived publishing token. No publishing secret is needed
in GitHub. See
[ADR 0007](adrs/adr-0007-bind-trusted-publication-to-a-qualified-archive.md)
for the trust boundary.

## Prepare and qualify

Update the manifest, both lockfiles, exact consumer requirements, changelog,
migration examples and release notes (`docs/releases/v<version>.md`). Run the
developer gates in order with `make check-fmt`, `make lint`, `make test`,
`make test-documentation-contracts`, `make test-feature-isolation`,
`make test-prepare-pg-worker`, `make test-workflow-contracts`,
`make markdownlint` and `make nixie`. Check the library with
`cargo +1.88 check --lib --locked --all-features`.

See the [Lading settings](developers-guide.md#release-tooling) for staging and
preflight behaviour.

Use a clean standalone clone at the precise candidate commit. Lading retains
Git metadata during staging, so a linked worktree's external Git directory can
change the result. Keep diagnostic files outside the checkout. Run the
following in Bash with uv and the repository toolchain installed.

```bash
set -euo pipefail
test -z "$(git status --porcelain)"
out=$(mktemp -d)
candidate="$out/candidate.json"
tool=scripts/release/release_candidate.py
PACKAGED_CONSUMER_POSTGRES_URL="${PACKAGED_CONSUMER_POSTGRES_URL:?set the disposable PostgreSQL test URL}" \
  make test-packaged-consumer PACKAGED_CONSUMER_DIAGNOSTICS="$out/consumers"
make package-crates
uv run --no-project --python 3.14 "$tool" record --candidate "$candidate" \
  --manifest-path Cargo.toml \
  --package-directory target/package --commit "$(git rev-parse HEAD)"
cat "$candidate"
tar -tzf "$out"/*.crate
test "$(cat "$out"/consumers/run-*/package-sha256.txt)" = "$(sha256sum "$out"/*.crate | cut -d' ' -f1)"
uv run --no-project --python 3.14 "$tool" survey --candidate "$candidate" --github-output "$out/survey"
grep -Fx 'action=publish' "$out/survey"
uv run --no-project --python 3.14 "$tool" digests --candidate "$candidate" --output "$out/digests"
make publish-check EXPECTED_DIGESTS="$out/digests" | tee "$out/rehearsal"
uv run --no-project --python 3.14 "$tool" check-rehearsal --candidate "$candidate" --report "$out/rehearsal"
```

Retain the output directory, including its consumer diagnostics. Review the
normalized manifest, licence, README, lockfile, source inventory and normal
dependency trees. Neither downstream fixture workspace belongs in the crate.
The SQLite consumers execute recursive queries in memory. Both packaged
PostgreSQL consumers execute a recursive query against the disposable
PostgreSQL service named by `PACKAGED_CONSUMER_POSTGRES_URL`; set that variable
and start a health-checked disposable server before running the packaged gate.
`make test-postgres` remains the separate embedded PostgreSQL integration lane.

Every pull request runs `release-dry-run.yml`, which calls the same read-only
`release-package.yml` as a tag. An already published version skips the upload
rehearsal. That result cannot qualify a new version. A merge, rebase or changed
commit requires fresh evidence, including a new archive digest.

## Publish and verify

After merge and separate release approval, identify the merge commit from the
release pull request. Repeat qualification at that revision. Confirm
`git merge-base --is-ancestor "$release_sha" origin/main` after fetching main.
Push an annotated tag at that exact SHA with the manifest version prefixed by
`v`. The branch tip may already contain later work.

Only the tag push starts `release.yml`. Before approving the environment,
compare the retained candidate with the qualified merge commit and digest. The
workflow checks main ancestry, reproduces the package, installs the locked tool
and obtains a short-lived token for Lading. A separate read-only job verifies
the registry checksum and downloaded bytes and runs a SQLite consumer. The
final job attaches the archive and checksums to the GitHub release. Versions
with a prerelease suffix are marked as prereleases.

## Recover an interrupted run

Inspect crates.io and the retained record first. The survey log and GitHub step
summary show the crate, version, checksum availability and decision.
Verification logs the matched revision and tag after checking registry bytes.
For a transient lookup or indexing failure, wait for the registry to settle and
rerun the original tag workflow. Keep the tag fixed. A matching published
version skips upload and proceeds to verification. An unpublished version can
resume publication after approval. A yanked version or different checksum
requires investigation and a new version. Never replace a public release or
move a tag to repair it. If only the GitHub step failed, check the draft and
rerun that step to complete the attachments. Create a draft only after
successfully listing all public and draft releases with `gh api` and using `jq`
to confirm that no tag matches. Resolve lookup failures or duplicate matches
before retrying. An already public release is left alone.

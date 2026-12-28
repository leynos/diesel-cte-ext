# Architectural decision record (ADR) 0007: Bind trusted publication to a qualified archive

## Status

Proposed.

## Date

2026-12-26.

## Context and problem statement

A consumer can only install the contents of the Cargo archive. Passing tests in
a checkout alone cannot establish that the upload contains those files. Cargo
also records the source revision, so even a clean squash merge can change the
archive digest. Publication is irreversible and an interrupted run may have
uploaded the crate before reporting failure.

## Options considered

A reusable publisher would give callers a route to the job that requests an
identity token. A custom uploader could send retained bytes directly, but it
would require this repository to maintain a registry client. Wireframe's ADR
0019 describes the alternative adopted here.[^1]

## Decision outcome

Share only the read-only packaging workflow between pull requests and tags.
Record the single crate's version, commit, tag and SHA-256. Require the tagged
commit on main and a protected environment before exchanging a GitHub OpenID
Connect (OIDC) identity for a short-lived crates.io token. Pin Lading and
require its staged archive to match the digest before publication. Verify the
download and exercise an exact-version consumer before announcing it.

An existing version is recoverable only when its registry checksum matches and
it has not been yanked. A lookup failure must stop the release. A pull request
can still check packaging when its version is already taken.

## Known risks and limitations

Cargo can run dependency build scripts during publication and packages again
for upload. The digest check on Cargo's upload archive can therefore detect a
difference after upload. The protected reviewer must examine the candidate, the
release tooling and dependency changes before granting access. The registry
download check blocks announcement on a mismatch. Reusing the version cannot
repair a bad upload.

## Verification

The [release procedure](../releasing-crates.md) describes the local rehearsal,
workflow contracts, owner settings and recovery checks.

[^1]: Wireframe
      [ADR 0019](https://github.com/leynos/wireframe/blob/df2f9681b3e6037fe98efe649f9abf08bbc3009e/docs/adrs/adr-0019-publish-the-workspace-through-trusted-publishing.md).

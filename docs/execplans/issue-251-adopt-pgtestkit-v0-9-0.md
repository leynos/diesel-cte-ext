# Adopt pgtestkit v0.9.0 as the embedded PostgreSQL test harness

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & Discoveries`, `Decision Log`,
and `Outcomes & Retrospective` are updated as work proceeds.

Status: IN PROGRESS

## Purpose / big picture

`pgtestkit` is the new name of `pg-embed-setup-unpriv`. Version 0.9.0 is the
first release published under the new package, crate path and setup binary name
while keeping the `pg_worker` helper, every `PG_*` environment variable,
`.pg.toml`, and the cache and data directory layouts unchanged. This repository
still depends on `pg-embed-setup-unpriv` 0.6.3, so the adoption crosses the
0.7.0, 0.8.0 and 0.9.0 migrations.

The observable outcome is that `Cargo.toml` depends on `pgtestkit = "0.9.0"`
with the `diesel-support` feature, `tests/postgres_recursive.rs` uses the
documented `pgtestkit::fixtures` and root re-exports, `make prepare-pg-worker`
installs the matching `pg_worker` from the locked `pgtestkit` release archive
and verifies its version, and a pull-request Continuous Integration (CI) lane
runs the PostgreSQL tests outside `cfg(coverage)` and records their count. The
library's public API and its Rust 1.86 minimum supported Rust version (MSRV)
check remain unchanged. Upstream guides are vendored at the release tag, the
assessment and postmortem are recorded in `docs/`, and superseded workarounds
are removed where `pgtestkit` 0.9.0 makes them unnecessary.

## Constraints

- Follow `AGENTS.md`; use `rust-router` and the smallest relevant follow-on
  skill for Rust work, and `python-router` for Python contract-test edits.
- Keep `pgtestkit` a dev-dependency only. The library's `rust-version = "1.86"`
  and the library-only `cargo +1.86 check --lib --locked --all-features` must
  continue to pass.
- Preserve SQLite and PostgreSQL backend and `async` feature independence. Do
  not include the feature-selection redesign from issue #204 in this change.
- Preserve per-test database isolation through template-cloned
  `TemporaryDatabase` values on the shared cluster handle.
- Preserve idempotent reruns and the prohibition on process-environment
  mutation (`clippy.toml` bans `set_var`/`remove_var`).
- Do not edit generated vendored upstream guides by hand. Record provenance in
  a repository-owned document.
- Do not adopt the old-name `pg-embed-setup-unpriv` 0.9.0 package, and do not
  use an unreleased checkout in place of the published crate.
- Keep ADR 0001 and completed ExecPlans as historical records.
- Run formatting, format checks, lint and tests sequentially for this
  worktree, logging bulky output under `/tmp`. Do not run concurrent Cargo
  gates in the same worktree.
- If a capability is missing, record the gap and consequences rather than
  adding hidden-API dependencies or weakening behaviour.

## Tolerances (exception triggers)

- Public API: any required change to `src/` public items stops the work for
  review.
- MSRV: if `cargo +1.86 check --lib --locked --all-features` fails solely due to
  the new dev-dependency, stop and record the blocker rather than raising
  `rust-version`.
- PostgreSQL tests: if the migrated PostgreSQL tests fail for the same reason
  after three corrective attempts, stop and document the evidence.
- Unresolved upstream blocker: partial migration is not presented as complete.
- Build time: a commit gate that compiles Rust may queue behind other agents
  through compile admission; wait rather than cancelling or retrying.

## Risks

- Risk: `pgtestkit` 0.9.0 requires Rust 1.94 and pulls `ortho_config` 0.12 and
  `postgresql_embedded` 0.22, which may affect the lockfile or the Rust 1.86
  library-only check. Mitigation: pin explicitly, regenerate the lockfile, and
  run the MSRV check early.
- Risk: `pg_worker` is now required for every lifecycle, including
  unprivileged test runs. Mitigation: provision it in `make test`, document
  direct invocations, and update the mutation workflow to install it.
- Risk: the prior unique `PG_RUNTIME_DIR`/`PG_DATA_DIR` run base and the
  `PG_PASSWORD` workflow pin were workarounds for older sharing behaviour.
  Mitigation: test repeated runs on 0.9.0 before removing them; keep an explicit
  justification for any mechanism retained.
- Risk: `coverage` builds compile the PostgreSQL tests to zero tests. Mitigation:
  add a pull-request lane that executes them and records the observed count.
- Risk: the vendoring helper formats Markdown and may need deterministic output.
  Mitigation: rerun the helper and verify the files are unchanged.

## Progress

- [x] (2026-12-17) Renamed the branch, set the Lody title and linked the session
  on issue #251.
- [x] (2026-12-17) Verified prerequisites: crates.io `pgtestkit` 0.9.0 checksum
  `be1bf85a822b7a7798c052977ab1936f4a7c945784401cb2a168e02ef46bd5b0`,
  `rust-version = "1.94"`, upstream tag `v0.9.0` resolves to commit
  `30f421f5ffa9647fd730bff33cf708223d4b7815`, and the release archive contains
  `pgtestkit` and `pg_worker`.
- [x] (2026-12-17) Vendored `docs/users-guide.md` and
  `docs/v0-9-0-migration-guide.md` from the verified tag into
  `docs/pgtestkit-users-guide.md` and
  `docs/pgtestkit-v0-9-0-migration-guide.md` using
  `agent-helper-scripts` revision `170c087825e98aae753c671ecee79a262264aa64`.
- [ ] Survey the baseline harness and record baseline measurements.
- [ ] Migrate the dependency, test code, worker provisioning, Makefile contract
  tests and CI lane.
- [ ] Verify gates, PostgreSQL test execution, idempotence and MSRV.
- [ ] Complete documentation, performance comparison and postmortem.
- [ ] Run CodeRabbit review, create the draft pull request and merge at
  equilibrium.

## Surprises & discoveries

- Observation: `pg_worker` 0.9.0 accepts only `setup`, `start`, `stop`,
  `cleanup` and `cleanup-full` plus a config path; it has no `--version` or
  `--help` flag. Evidence: running the release binary with `--version` returns
  `InvalidArgs("unknown operation '--version'")`. Impact: alignment is checked
  through the sibling `pgtestkit --version` binary shipped in the same release
  archive; a direct worker version query is an upstream recommendation.

- Observation: `cargo binstall pgtestkit@0.9.0` installs both `pgtestkit` and
  `pg_worker` from the GitHub release archive in about 2.2 seconds on this host.
  Evidence: `/tmp/pgtestkit-binstall-test.out`. Impact: the source build in
  `prepare-pg-worker` can be retired.

- Observation: vendored guide diffs contain only the generated provenance note,
  reflowed prose and revision-pinned absolute URLs to upstream files not
  imported here. Evidence: `diff -u` against the verified checkout. Impact:
  the vendoring is faithful to the tagged commit.

## Decision Log

- Decision: Execute the plan immediately without a separate approval pause.
  Rationale: the task explicitly authorizes implementation, verification,
  push, draft PR creation and merge, and the repository's `AGENTS.md` requires
  keeping the ExecPlan current during execution. Date/Author: 2026-12-17,
  implementation agent.

- Decision: Use `pgtestkit::fixtures::shared_cluster_handle` and keep the
  shared-cluster plus template-clone architecture. Rationale: ADR 0001 records
  that architecture, the 0.9.0 migration guide names `fixtures` as the
  documented home, and no removed API is used by this repository. Date/Author:
  2026-12-17, implementation agent.

- Decision: Provision `pg_worker` from the release archive with `cargo binstall`
  and verify the installed archive's `pgtestkit --version` against the locked
  `pgtestkit` version. Rationale: the issue prefers the release archive and asks
  for a version check rather than convention; `pg_worker` exposes no version
  flag at 0.9.0. Date/Author: 2026-12-17, implementation agent.

## Context and orientation

The repository is the Rust library crate `diesel-cte-ext`. The only harness
consumer is `tests/postgres_recursive.rs`, gated by
`#![cfg(all(feature = "postgres", not(coverage)))]`, with eight calls to
`shared_cluster_handle()`, template database creation and sync/async Diesel
connections. `Makefile` builds `pg_worker` from source by locating the locked
`pg-embed-setup-unpriv` package with `jq`; `tests/prepare_pg_worker_makefile.sh`
tests that recipe. `.github/workflows/ci.yml` runs `make test-prepare-pg-worker`
and the coverage lane, while the mutation workflow sets `PG_PASSWORD` and
assumes no worker is needed for unprivileged runs.

Documentation mentions of the harness live in `README.md`,
`docs/users-guide.md`, `docs/developers-guide.md`, `AGENTS.md` and the
vendored `docs/pg-embed-setup-unpriv-users-guide.md`. The latter is superseded
by `docs/pgtestkit-users-guide.md`, together with
`docs/pgtestkit-v0-9-0-migration-guide.md`.

## Milestones

1. Baseline and assessment: record revisions, locked versions, baseline test
   counts, worker build time and cold/warm PostgreSQL test wall times; classify
   every harness site.
2. Harness migration: pin `pgtestkit = "0.9.0"`, migrate the test code, replace
   the worker source build with version-checked release installation, update
   the Makefile script tests, update the mutation workflow, and add a
   pull-request lane that executes the PostgreSQL tests.
3. Verification and evaluation: run formatting, lint, type checking, tests,
   MSRV check, synthetic async contract test, cold-cache and warm-cache
   measurements, repeated-run idempotence, worker-failure checks and
   timezone-alias verification.
4. Documentation and postmortem: retire the old guide, update repository
   documentation, record provenance and benchmark methodology, write
   `docs/postmortems/pgtestkit-v0-9-0-adoption.md`, raise or link upstream
   findings, update related issues and PRs, push and open the draft PR.

## Concrete steps

- Update `Cargo.toml` and run `cargo update -p pg-embed-setup-unpriv --precise
  0.9.0`/`cargo generate-lockfile` as appropriate so `pgtestkit` 0.9.0 and a
  single `ortho_config` 0.12 resolve.
- Update `tests/postgres_recursive.rs` imports to `pgtestkit::fixtures` and
  `pgtestkit::{BootstrapResult, ClusterHandle, TemporaryDatabase}`; add an
  explicit timezone assertion for a real Diesel connection if not already
  covered.
- Rewrite `Makefile` `prepare-pg-worker` to install the locked version through
  `cargo binstall` and verify `pgtestkit --version`; remove unused profile
  variables and rewrite `tests/prepare_pg_worker_makefile.sh` to cover
  successful install, reuse, metadata failure, binstall failure and version
  mismatch.
- Update `.github/workflows/ci.yml` with a pull-request step or job that installs
  the worker and runs `cargo test --all-features --test postgres_recursive`
  outside coverage, logging the test count. Update
  `.github/workflows/mutation-testing.yml` and its contract test for worker
  provisioning and the policy for `PG_PASSWORD`.
- Update repository docs and vendored-guide links; remove the superseded
  `docs/pg-embed-setup-unpriv-users-guide.md`.
- Run `make fmt`, `make check-fmt`, `make markdownlint`, `make nixie`,
  `make lint`, `make test`, `cargo +1.86 check --lib --locked --all-features`,
  `make test-prepare-pg-worker`, `make test-workflow-contracts`, and the
  PostgreSQL test binary with cold and warm caches.
- Create the postmortem and link it from issue #251 and the PR.

## Validation and acceptance

- `rg 'pg-embed-setup-unpriv|pg_embedded_setup_unpriv'` finds no active
  dependency, crate path, binary name or link; historical ADR/ExecPlans remain.
- `cargo tree -e normal --locked` shows no `pgtestkit`; `cargo tree -e dev
  --locked` shows one `pgtestkit` 0.9.0 and one `ortho_config` version.
- `make test` and the pull-request PostgreSQL lane pass and print a non-zero
  PostgreSQL test count (eight tests expected: six synchronous plus two async
  when the `async` feature is enabled).
- Repeated `cargo test --all-features --test postgres_recursive` runs pass,
  including from a fresh binary cache and with an extraction check for
  `share/timezone/UTC` and `share/timezone/Etc/UTC`.
- `make prepare-pg-worker` succeeds from the release archive, rejects a
  version mismatch, and is idempotent.
- Upstream guides match the verified tag and all repository documentation
  gates pass.

## Idempotence and recovery

Vendoring can be rerun with the same command against the pinned commit; a
mismatch returns a diff. Worker installation reuses an existing versioned
directory only after the `pgtestkit --version` check. If a gate fails, read
its `/tmp` log, apply the fix, and rerun sequentially. No destructive global
state is changed.

## Outcomes & Retrospective

Pending implementation. This section will record what changed, the measured
before/after results, and any retained limitations.

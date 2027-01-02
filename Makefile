.PHONY: prepare help all clean test test-postgres test-feature-isolation prepare-feature-isolation \
	build release lint typecheck fmt check-fmt markdownlint nixie \
	fetch-locked prepare-pg-worker prepare-nested-builds spelling \
	test-prepare-pg-worker test-workflow-contracts interrogate test-packaged-consumer

.DEFAULT_GOAL := build

prepare: install-lading ## Install the locked development environment, offline first


TARGET ?= libdiesel-cte-ext.rlib

CARGO ?= cargo
BUILD_JOBS ?=
RUST_FLAGS ?= -D warnings
CARGO_FLAGS ?= --all-targets --all-features
CLIPPY_FLAGS ?= $(CARGO_FLAGS) -- $(RUST_FLAGS)
TEST_FLAGS ?= $(CARGO_FLAGS)
# What the nested-build warm-up builds with: CARGO_FLAGS, the build shape every
# cargo gate here shares (features, profile, target), without `--all-targets`,
# which would select every test target. Build options belong in CARGO_FLAGS.
# TEST_FLAGS only selects tests (a name, `--`), and a selection must not reach
# the warm-up: it would fail it or select nothing.
WARM_FLAGS ?= $(filter-out --all-targets,$(CARGO_FLAGS))
MDLINT ?= markdownlint-cli2
RUSTFMT ?= rustfmt
# `make fmt` and `make check-fmt` call mdtablefix directly. `--git` selects the
# Markdown files Git tracks and `--include-untracked` adds the untracked files
# Git does not ignore, so a new document is formatted before it is staged.
# Both modes need mdtablefix 0.6.0 or later; CI pins the version at the
# install-mdtablefix step.
MDTABLEFIX ?= mdtablefix
MDTABLEFIX_SELECT = --git --include-untracked
MDTABLEFIX_RULES = --wrap --renumber --breaks --ellipsis --fences
NIXIE ?= nixie
WHITAKER ?= whitaker
# Every uv call except spelling and release tooling goes through the vendored helper,
# which cleans the environment, uses the global uv cache, runs offline first and
# goes online at most once. The builder runs directly at its release tag,
# because the spelling baseline requires that form and the helper accepts only
# a full commit. See
# https://github.com/leynos/shared-actions/tree/main/uv_gate for the contract.
# `scripts/uv_gate.py` is the shared-actions helper, vendored byte for byte, so
# update it by copying the canonical file, never by editing it here. The helper
# finds uv on PATH (outside ~/.lody, which it removes), so there is no UV
# override: put the uv you want first. It needs python3 3.9 or newer. A uv
# that reports only `Git operation failed` for a Git source missing from the
# cache is not retried online: warm the cache once with `uv tool run`.
UV_GATE ?= python3 scripts/uv_gate.py
UV ?= uv
# The helper finds uv on PATH, so a caller's UV=/path/to/uv is honoured by putting
# that uv's directory first on PATH for every recipe.
export PATH := $(if $(findstring /,$(UV)),$(patsubst %/,%,$(dir $(UV))):)$(PATH)

# The CV-005 CodeScene contracts live in shared-actions and run from a full
# commit, so a fix is a pin bump. `.github/cv005.toml` holds this repository's
# only parameters.
CV005_CONTRACTS_REF ?= 88977798a5c3bae1549afb99642529488c665276
CV005_CONTRACTS = $(UV_GATE) tool --python 3.13 \
	--from 'git+https://github.com/leynos/shared-actions@$(CV005_CONTRACTS_REF)\#subdirectory=packages/cv005-contracts' \
	-- cv005-contracts

TYPOS_CONFIG_BUILDER_VERSION ?= v0.1.3
TYPOS_CONFIG_BUILDER = uv tool run --python 3.14 --from \
	"git+https://github.com/leynos/typos-config-builder.git@$(TYPOS_CONFIG_BUILDER_VERSION)" \
	typos-config-builder
PG_WORKER_PATH ?= $(CURDIR)/target/pg_worker
# A project-local derived root: pgtestkit creates install/ and per-cluster data
# slots beneath it, sweeps dead slots, and isolates concurrent test processes.
PG_EMBED_ROOT ?= $(CURDIR)/target/pg-embed
FEATURE_ISOLATION_MANIFEST ?= $(CURDIR)/tests/feature_isolation/Cargo.toml
# Location of repository helper scripts independent of a caller-overridden
# CURDIR (the worker contract tests point CURDIR at a scratch workspace).
MAKEFILE_DIR := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
PACKAGED_CONSUMER_SCRIPT ?= $(CURDIR)/scripts/test_packaged_consumer.py
PACKAGED_CONSUMER_DIAGNOSTICS ?= $(CURDIR)/target/packaged-consumer/diagnostics
PACKAGED_CONSUMER_POSTGRES_URL ?=
# Preserve the raw command-line or inherited value before exporting it as
# environment data, so literal `$` sequences in a password are not expanded.
override PACKAGED_CONSUMER_POSTGRES_URL := $(value PACKAGED_CONSUMER_POSTGRES_URL)
export PACKAGED_CONSUMER_POSTGRES_URL
PACKAGED_CONSUMER_SOURCES = tests/packaged_consumer/sqlite-baseline/src/lib.rs \
	tests/packaged_consumer/sqlite-bundled/src/lib.rs \
	tests/packaged_consumer/postgres-baseline/src/lib.rs \
	tests/packaged_consumer/sqlite-async/src/lib.rs \
	tests/packaged_consumer/postgres-async/src/lib.rs
PYTHON ?= python3

# The development build standard (concordat rule `rust-build-defaults`):
# the mold linker on Linux. The pin is stable, so the nightly-only parallel
# frontend flag is not used. An assigned RUSTFLAGS replaces every
# `rustflags` table in .cargo/config.toml, so each recipe that sets it
# composes this onto any inherited value (CI's setup-rust exports one),
# except coverage, which stays on the platform linker.
BUILD_HOST_OS := $(shell uname -s)
STANDARD_RUSTFLAGS := $(if $(filter Linux,$(BUILD_HOST_OS)),-Clink-arg=-fuse-ld=mold)

build: target/debug/$(TARGET) ## Build debug binary
release: target/release/$(TARGET) ## Build release binary

all: check-fmt lint test test-feature-isolation test-packaged-consumer test-prepare-pg-worker test-workflow-contracts ## Perform a comprehensive check of code

clean: ## Remove build artifacts
	$(CARGO) clean

fetch-locked: ## Fetch the locked dependencies once, before anything builds
	@set -eu; \
	if [ -x "$(CARGO)" ]; then \
		"$(CARGO)" fetch --locked --target "$${CARGO_BUILD_TARGET:-host-tuple}"; \
	else \
		$(CARGO) fetch --locked --target "$${CARGO_BUILD_TARGET:-host-tuple}"; \
	fi

prepare-nested-builds: fetch-locked ## Pay for trybuild's nested builds before the timed run
	# Build the test binaries under the run's own flags, then run the trybuild
	# binary once, because a plain `--no-run` leaves trybuild's own build tree
	# (<target>/tests/trybuild) empty.
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test --no-run --all-targets $(WARM_FLAGS) $(BUILD_JOBS)
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test --test trybuild $(WARM_FLAGS) $(BUILD_JOBS)

test: prepare-pg-worker prepare-nested-builds test-documentation-contracts ## Run tests with warnings treated as errors
	PG_EMBEDDED_WORKER="$(PG_WORKER_PATH)" PG_EMBED_ROOT="$(PG_EMBED_ROOT)" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test $(TEST_FLAGS) $(BUILD_JOBS)

test-postgres: prepare-pg-worker ## Run PostgreSQL integration tests outside the coverage cfg
	PG_EMBEDDED_WORKER="$(PG_WORKER_PATH)" PG_EMBED_ROOT="$(PG_EMBED_ROOT)" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test --all-features --test postgres_recursive $(BUILD_JOBS)

prepare-feature-isolation: prepare-pg-worker ## Build the fixture test targets before the matrix runs
	# The fixtures are a separate workspace with their own lockfile, so fetch it
	# before the nested offline Cargo commands. Building every fixture target
	# here warms the matrix, mirroring `prepare-nested-builds` for trybuild.
	$(CARGO) fetch --locked --manifest-path "$(FEATURE_ISOLATION_MANIFEST)"
	CARGO_TARGET_DIR="$(CURDIR)/target/feature-isolation" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test --manifest-path "$(FEATURE_ISOLATION_MANIFEST)" --workspace --no-run --locked --offline

test-feature-isolation: prepare-feature-isolation ## Prove backend and async features stay independently selectable downstream
	PG_EMBEDDED_WORKER="$(PG_WORKER_PATH)" PG_EMBED_ROOT="$(PG_EMBED_ROOT)" CARGO_TARGET_DIR="$(CURDIR)/target/feature-isolation/harness" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test --manifest-path "$(FEATURE_ISOLATION_MANIFEST)" -p feature-isolation-harness --lib --locked --offline -- --include-ignored

test-packaged-consumer: ## Qualify fresh resolver-2 consumers against the packaged archive
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(PYTHON) "$(PACKAGED_CONSUMER_SCRIPT)" --repo-root "$(CURDIR)" --diagnostics-dir "$(PACKAGED_CONSUMER_DIAGNOSTICS)" --cargo "$(CARGO)"

prepare-pg-worker: fetch-locked ## Install the pg_worker matching the locked pgtestkit release
	@set -eu; \
		version="$$(CARGO="$(CARGO)" bash "$(MAKEFILE_DIR)scripts/resolve_pgtestkit_version.sh" "$(dir $(FEATURE_ISOLATION_MANIFEST))Cargo.lock")"; \
		CARGO="$(CARGO)" bash "$(MAKEFILE_DIR)scripts/prepare_pg_worker.sh" "$$version" "$(CURDIR)" "$(PG_WORKER_PATH)"

test-prepare-pg-worker: ## Test pg_worker release installation and version checks
	bash tests/prepare_pg_worker_makefile.sh

test-workflow-contracts: ## Validate the mutation-testing and CodeScene coverage workflow contracts
	$(CV005_CONTRACTS) check --repository .
	$(UV_GATE) tool --python 3.13 --from 'pytest==9.2.0' --with 'pyyaml==6.0.3' --with 'hypothesis==6.151.9' -- pytest tests/workflow_contracts -q

target/%/$(TARGET): ## Build binary in debug or release mode
	$(if $(findstring release,$(@)),RUSTFLAGS="$${RUSTFLAGS-}",RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(STANDARD_RUSTFLAGS)") $(CARGO) build $(BUILD_JOBS) $(if $(findstring release,$(@)),--release)

# Interrogate measures docstring presence over every Python file the repository
# owns. Add a new Python directory to INTERROGATE_TARGETS. No `--python` pin: a
# managed interpreter would be downloaded, and a PyO3 build could link it.
INTERROGATE_VERSION ?= 1.7.0
INTERROGATE_TARGETS ?= scripts tests
# Level 2 prints a MISSED row per undocumented definition, which the
# `interrogate` target fails on: the rounded percentage alone passes a lone gap.
INTERROGATE_FLAGS ?= -vv --fail-under 100
INTERROGATE = $(UV_GATE) tool \
	--from 'interrogate==$(INTERROGATE_VERSION)' -- interrogate

# Interrogate rounds its percentage to one decimal, so `--fail-under 100` alone
# passes a lone gap in a large repository; fail on any MISSED row as well.
interrogate: ## Enforce complete Python docstring coverage
	@report="$$($(INTERROGATE) $(INTERROGATE_FLAGS) $(INTERROGATE_TARGETS))"; \
	  status=$$?; \
	  printf '%s\n' "$$report"; \
	  test "$$status" -eq 0 || exit "$$status"; \
	  if printf '%s\n' "$$report" | grep -q '| *MISSED *|'; then \
	    printf '%s\n' 'interrogate: undocumented definitions remain; see the MISSED rows above' >&2; \
	    exit 1; \
	  fi

# Whitaker runs under the toolchain its installer manages, so it takes none of
# the development standard: its literal `RUSTFLAGS` displaces the `rustflags`
# tables (no `mold`) and inherits nothing from the caller.
lint: interrogate yamllint actionlint ## Run Clippy and the Whitaker Dylint suite with warnings denied
	RUSTDOCFLAGS="$(RUSTDOC_FLAGS)" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(STANDARD_RUSTFLAGS)" $(CARGO) doc --no-deps
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(STANDARD_RUSTFLAGS)" $(CARGO) clippy $(CLIPPY_FLAGS)
	RUSTFLAGS="-D warnings" $(WHITAKER) --all -- $(CARGO_FLAGS)

typecheck: ## Type-check every target with all features enabled
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(STANDARD_RUSTFLAGS)" $(CARGO) check $(CARGO_FLAGS)

fmt: ## Format Rust and Markdown sources
	$(CARGO) fmt --all
	$(CARGO) fmt --manifest-path "$(FEATURE_ISOLATION_MANIFEST)" --all
	$(RUSTFMT) --edition 2024 $(PACKAGED_CONSUMER_SOURCES)
	$(MDTABLEFIX) --in-place $(MDTABLEFIX_SELECT) $(MDTABLEFIX_RULES)
	$(MDLINT) --fix "**/*.md"

check-fmt: ## Verify formatting
	$(CARGO) fmt --all -- --check
	$(CARGO) fmt --manifest-path "$(FEATURE_ISOLATION_MANIFEST)" --all -- --check
	$(RUSTFMT) --edition 2024 --check $(PACKAGED_CONSUMER_SOURCES)
	$(MDTABLEFIX) --check $(MDTABLEFIX_SELECT) $(MDTABLEFIX_RULES)

markdownlint: spelling ## Lint Markdown files and enforce repository spelling
	$(MDLINT) '**/*.md'

spelling: ## Enforce en-GB-oxendict spelling
	$(TYPOS_CONFIG_BUILDER) gate --repository .

nixie: ## Validate Mermaid diagrams
	$(NIXIE) --no-sandbox

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) | \
	awk 'BEGIN {FS=":"; printf "Available targets:\n"} {printf "  %-20s %s\n", $$1, $$2}'

YAMLLINT ?= yamllint
ACTIONLINT ?= actionlint

.PHONY: yamllint actionlint

# yamllint reads `.yamllint.yml`, which extends `.yamllint-estate.yml`, and
# resolves that path against the current directory, so run it from the root.
yamllint: SHELL := bash
yamllint: .SHELLFLAGS := -eo pipefail -c
yamllint: ## Lint every tracked YAML file strictly
	git ls-files -z '*.yml' '*.yaml' | xargs -0 -r $(YAMLLINT) --strict --

actionlint: ## Lint the GitHub Actions workflows, including their shell scripts
	$(ACTIONLINT)

.PHONY: package-crates install-lading publish-check publish-crates
# Use the locked Git revision even on a fresh runner. Sync before requesting
# credentials and invoke the installed binary directly during publication.
LADING := tools/lading/.venv/bin/lading
EXPECTED_DIGESTS ?=

package-crates: ## Verify the single crate from a clean checkout
	RUSTFLAGS="$${RUSTFLAGS-}" $(CARGO) package --locked -p diesel-cte-ext

install-lading: ## Install the pinned release tool before authentication
	$(UV_GATE) prepare --python 3.14 --project tools/lading

publish-check: install-lading ## Rehearse without uploading
	RUSTFLAGS="$${RUSTFLAGS-}" $(LADING) publish --workspace-root . --forbid-dirty \
		$(if $(strip $(EXPECTED_DIGESTS)),--expect-digests "$(EXPECTED_DIGESTS)")

publish-crates: ## Upload only the qualified archive in the protected job
	$(if $(strip $(EXPECTED_DIGESTS)),,$(error publish-crates requires EXPECTED_DIGESTS))
	RUSTFLAGS="$${RUSTFLAGS-}" $(LADING) publish --workspace-root . --live \
		--forbid-dirty --skip-preflight --expect-digests "$(EXPECTED_DIGESTS)"

.PHONY: prepare-documentation-contracts test-documentation-contracts

prepare-documentation-contracts: fetch-locked prepare-pg-worker ## Generate and warm tests loaded directly from maintained documentation
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) build $(BUILD_JOBS) --examples --locked --offline
	$(PYTHON) scripts/test_documentation_contracts.py --prepare
	$(CARGO) fetch --manifest-path target/documentation-contracts/Cargo.toml
	@for manifest in target/documentation-contracts/consumers/*/Cargo.toml; do \
		$(CARGO) fetch --manifest-path "$$manifest" || { $(PYTHON) scripts/test_documentation_contracts.py --locations; exit 1; }; \
		CARGO_TARGET_DIR="$(CURDIR)/target/documentation-contracts/target" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) check $(BUILD_JOBS) --manifest-path "$$manifest" --locked --offline || { $(PYTHON) scripts/test_documentation_contracts.py --locations; exit 1; }; \
	done
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test $(BUILD_JOBS) --manifest-path target/documentation-contracts/Cargo.toml --locked --offline --no-run || { $(PYTHON) scripts/test_documentation_contracts.py --locations; exit 1; }

test-documentation-contracts: prepare-documentation-contracts ## Execute the documentation semantic contracts offline
	$(PYTHON) scripts/test_documentation_contracts.py --check
	PG_EMBEDDED_WORKER="$(PG_WORKER_PATH)" PG_EMBED_ROOT="$(PG_EMBED_ROOT)" RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) test $(BUILD_JOBS) --manifest-path target/documentation-contracts/Cargo.toml --locked --offline || { $(PYTHON) scripts/test_documentation_contracts.py --locations; exit 1; }
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) run $(BUILD_JOBS) --offline --locked --example sqlite_fibonacci
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) run $(BUILD_JOBS) --offline --locked --example sqlite_directory
	RUSTFLAGS="$${RUSTFLAGS:+$$RUSTFLAGS }$(RUST_FLAGS) $(STANDARD_RUSTFLAGS)" $(CARGO) run $(BUILD_JOBS) --offline --locked --example sqlite_dsl_recursive

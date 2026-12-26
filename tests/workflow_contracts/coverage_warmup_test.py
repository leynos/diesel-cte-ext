"""Check the UI build warm-up in ci.yml and coverage-main.yml.

Compare event selection, step order and compiler flags with each coverage
action so the trybuild fixtures reuse their nested dependency builds."""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


@pytest.mark.parametrize(
    "workflow,job", [("ci.yml", "build-test"), ("coverage-main.yml", "coverage-upload")]
)
def test_trybuild_is_warm_before_coverage(workflow: str, job: str) -> None:
    """The warm-up must run before measurement under the same event and flags."""
    document = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    steps = document["jobs"][job]["steps"]
    coverage = next(
        step for step in steps if "/generate-coverage@" in step.get("uses", "")
    )
    warm = next(step for step in steps if step.get("name") == "Warm trybuild for coverage")
    assert steps.index(warm) < steps.index(coverage), "prepare the UI build first"
    assert warm.get("if") == coverage.get("if"), "warm every measured event"
    assert warm["env"]["RUSTFLAGS"] == coverage["env"]["RUSTFLAGS"], "align flags"
    assert warm["run"].splitlines() == [
        "make fetch-locked",
        "cargo test --workspace --locked --offline --test trybuild",
    ], "fetch first, then execute the offline default-feature harness"

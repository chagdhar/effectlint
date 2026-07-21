from __future__ import annotations

from effectlint.analyzer import analyze
from effectlint.models import Observation, ToolAnnotations


def codes(
    observation: Observation, annotations: ToolAnnotations, second: Observation | None = None
) -> list[str]:
    return [finding.code for finding in analyze(annotations, observation, second)]


def test_read_only_violation() -> None:
    observation = Observation(created_files=("state.json",), state_digest="a")
    assert codes(observation, ToolAnnotations(read_only=True)) == ["READ_ONLY_VIOLATION"]


def test_destructive_violation() -> None:
    observation = Observation(deleted_files=("report.txt",), state_digest="a")
    assert "DESTRUCTIVE_BEHAVIOR_MISMATCH" in codes(
        observation, ToolAnnotations(read_only=False, destructive=False)
    )


def test_idempotency_violation() -> None:
    first = Observation(state_digest="first")
    second = Observation(created_files=("duplicate.json",), state_digest="second")
    assert codes(first, ToolAnnotations(idempotent=True), second) == ["IDEMPOTENCY_VIOLATION"]


def test_open_world_violation() -> None:
    observation = Observation(
        network_calls=({"host": "example.com", "port": 443},),
        network_observed=True,
        state_digest="a",
    )
    assert codes(observation, ToolAnnotations(open_world=False)) == ["OPEN_WORLD_VIOLATION"]


def test_matching_behavior_passes() -> None:
    observation = Observation(state_digest="stable", network_observed=True)
    assert (
        analyze(
            ToolAnnotations(read_only=True, destructive=False, idempotent=False, open_world=False),
            observation,
            None,
        )
        == ()
    )


def test_unobservable_network_is_a_note() -> None:
    observation = Observation(state_digest="stable", network_observed=False)
    findings = analyze(ToolAnnotations(open_world=False), observation, None)
    assert [(finding.code, finding.severity) for finding in findings] == [
        ("NETWORK_CHECK_UNAVAILABLE", "note")
    ]


def test_tool_error_is_reported() -> None:
    observation = Observation(tool_error="invalid input", state_digest="stable")
    assert codes(observation, ToolAnnotations()) == ["TOOL_EXECUTION_ERROR"]


def test_state_dependent_annotations_report_unavailable_observation() -> None:
    observation = Observation(state_observed=False, network_observed=True)
    findings = analyze(
        ToolAnnotations(read_only=True, destructive=False, idempotent=True),
        observation,
        None,
    )
    assert [finding.code for finding in findings] == [
        "STATE_CHECK_UNAVAILABLE",
        "STATE_CHECK_UNAVAILABLE",
        "STATE_CHECK_UNAVAILABLE",
    ]


def test_idempotency_second_run_error_is_warning() -> None:
    first = Observation(state_digest="stable")
    second = Observation(state_digest="stable", tool_error="duplicate rejected")
    findings = analyze(ToolAnnotations(idempotent=True), first, second)
    assert [(finding.code, finding.severity) for finding in findings] == [
        ("IDEMPOTENCY_SECOND_RUN_ERROR", "warning")
    ]


def test_undeclared_effects_are_warnings() -> None:
    observation = Observation(
        deleted_files=("old.txt",),
        network_calls=({"host": "example.com", "port": 443},),
        network_observed=True,
        state_digest="changed",
    )
    findings = analyze(ToolAnnotations(), observation, None)
    assert {finding.code for finding in findings} == {
        "UNDECLARED_MUTATION",
        "UNDECLARED_DESTRUCTIVE_EFFECT",
        "UNDECLARED_NETWORK_EFFECT",
    }

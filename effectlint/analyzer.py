from __future__ import annotations

from .models import Finding, Observation, ToolAnnotations


def analyze(
    annotations: ToolAnnotations,
    first: Observation,
    second: Observation | None,
) -> tuple[Finding, ...]:
    findings: list[Finding] = []

    if first.tool_error:
        findings.append(
            Finding(
                code="TOOL_EXECUTION_ERROR",
                severity="error",
                message="The MCP tool returned an error during the probe.",
                evidence={"error": first.tool_error},
                remediation=(
                    "Make the probe input valid or fix the tool before relying on its annotations."
                ),
            )
        )

    if annotations.read_only is True:
        if first.has_mutation:
            findings.append(
                Finding(
                    code="READ_ONLY_VIOLATION",
                    severity="error",
                    message="Tool is marked read-only but changed local state.",
                    evidence=_mutation_evidence(first),
                    remediation="Remove the mutation or set readOnlyHint to false.",
                )
            )
        elif not first.state_observed:
            findings.append(_state_check_unavailable("readOnlyHint"))

    if annotations.destructive is False:
        if first.has_destructive_effect:
            findings.append(
                Finding(
                    code="DESTRUCTIVE_BEHAVIOR_MISMATCH",
                    severity="error",
                    message="Tool is marked non-destructive but removed data.",
                    evidence={
                        "deleted_files": list(first.deleted_files),
                        "database_changes": list(first.database_changes),
                    },
                    remediation=("Make the operation additive or set destructiveHint to true."),
                )
            )
        elif not first.state_observed:
            findings.append(_state_check_unavailable("destructiveHint"))

    if annotations.idempotent is True:
        if not first.state_observed:
            findings.append(_state_check_unavailable("idempotentHint"))
        elif second is None:
            findings.append(
                Finding(
                    code="IDEMPOTENCY_NOT_TESTED",
                    severity="warning",
                    message="Tool is marked idempotent but a second execution was not completed.",
                    remediation="Provide a repeatable probe and ensure the first call succeeds.",
                )
            )
        elif second.tool_error:
            findings.append(
                Finding(
                    code="IDEMPOTENCY_SECOND_RUN_ERROR",
                    severity="warning",
                    message=(
                        "The second identical call failed, so idempotency could not be verified."
                    ),
                    evidence={"error": second.tool_error},
                )
            )
        elif second.state_digest != first.state_digest:
            findings.append(
                Finding(
                    code="IDEMPOTENCY_VIOLATION",
                    severity="error",
                    message="Repeating the same call changed persistent state again.",
                    evidence={
                        "first_state_digest": first.state_digest,
                        "second_state_digest": second.state_digest,
                        "second_run_mutations": _mutation_evidence(second),
                    },
                    remediation="Add an idempotency key or set idempotentHint to false.",
                )
            )

    if annotations.open_world is False:
        if first.network_calls:
            findings.append(
                Finding(
                    code="OPEN_WORLD_VIOLATION",
                    severity="error",
                    message="Tool is marked closed-world but attempted a network connection.",
                    evidence={"network_calls": list(first.network_calls)},
                    remediation="Remove the external call or set openWorldHint to true.",
                )
            )
        elif not first.network_observed:
            findings.append(
                Finding(
                    code="NETWORK_CHECK_UNAVAILABLE",
                    severity="note",
                    message="Network behavior was not observable for this server command.",
                    remediation=(
                        "Use Python instrumentation or run EffectLint inside an "
                        "OS-level sandbox with network telemetry."
                    ),
                )
            )

    if annotations.read_only is None and first.has_mutation:
        findings.append(
            Finding(
                code="UNDECLARED_MUTATION",
                severity="warning",
                message="Tool changed state without declaring readOnlyHint.",
                evidence=_mutation_evidence(first),
                remediation="Declare readOnlyHint explicitly.",
            )
        )

    if annotations.destructive is None and first.has_destructive_effect:
        findings.append(
            Finding(
                code="UNDECLARED_DESTRUCTIVE_EFFECT",
                severity="warning",
                message="Tool removed data without declaring destructiveHint.",
                evidence=_mutation_evidence(first),
                remediation="Declare destructiveHint explicitly.",
            )
        )

    if annotations.open_world is None and first.network_observed and first.network_calls:
        findings.append(
            Finding(
                code="UNDECLARED_NETWORK_EFFECT",
                severity="warning",
                message="Tool made a network connection without declaring openWorldHint.",
                evidence={"network_calls": list(first.network_calls)},
                remediation="Declare openWorldHint explicitly.",
            )
        )

    return tuple(findings)


def scan_error(message: str) -> tuple[Finding, ...]:
    return (
        Finding(
            code="SCAN_ERROR",
            severity="error",
            message="EffectLint could not complete this tool probe.",
            evidence={"error": message},
            remediation=(
                "Check the server logs, probe input, timeout, and manifest configuration."
            ),
        ),
    )


def _state_check_unavailable(annotation: str) -> Finding:
    return Finding(
        code="STATE_CHECK_UNAVAILABLE",
        severity="note",
        message=f"Persistent state was not observable, so {annotation} was not verified.",
        evidence={"annotation": annotation},
        remediation=(
            "Configure a local workspace or run the server in an observable test environment."
        ),
    )


def _mutation_evidence(observation: Observation) -> dict[str, object]:
    return {
        "created_files": list(observation.created_files),
        "modified_files": list(observation.modified_files),
        "deleted_files": list(observation.deleted_files),
        "database_changes": list(observation.database_changes),
    }

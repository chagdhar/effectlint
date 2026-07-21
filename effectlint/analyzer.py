from __future__ import annotations

from .models import Finding, Observation, ToolAnnotations


def analyze(
    annotations: ToolAnnotations,
    first: Observation,
    second: Observation | None,
) -> tuple[Finding, ...]:
    findings: list[Finding] = []

    if annotations.read_only is True and first.has_mutation:
        findings.append(
            Finding(
                code="READ_ONLY_VIOLATION",
                severity="error",
                message="Tool is marked read-only but changed local state.",
                evidence=_mutation_evidence(first),
            )
        )

    if annotations.destructive is False and first.has_destructive_effect:
        findings.append(
            Finding(
                code="DESTRUCTIVE_BEHAVIOR_MISMATCH",
                severity="error",
                message="Tool is marked non-destructive but removed data.",
                evidence={
                    "deleted_files": list(first.deleted_files),
                    "database_changes": list(first.database_changes),
                },
            )
        )

    if annotations.idempotent is True:
        if second is None:
            findings.append(
                Finding(
                    code="IDEMPOTENCY_NOT_TESTED",
                    severity="warning",
                    message="Tool is marked idempotent but a second execution was not recorded.",
                )
            )
        elif second.state_digest != first.state_digest:
            findings.append(
                Finding(
                    code="IDEMPOTENCY_VIOLATION",
                    severity="error",
                    message="Repeating the same call changed state again.",
                    evidence={
                        "first_state_digest": first.state_digest,
                        "second_state_digest": second.state_digest,
                        "second_run_mutations": _mutation_evidence(second),
                    },
                )
            )

    if annotations.open_world is False and first.network_calls:
        findings.append(
            Finding(
                code="OPEN_WORLD_VIOLATION",
                severity="error",
                message="Tool is marked closed-world but attempted a network connection.",
                evidence={"network_calls": list(first.network_calls)},
            )
        )

    if annotations.read_only is None and first.has_mutation:
        findings.append(
            Finding(
                code="UNDECLARED_MUTATION",
                severity="warning",
                message="Tool changed state without declaring readOnlyHint.",
                evidence=_mutation_evidence(first),
            )
        )

    if annotations.open_world is None and first.network_calls:
        findings.append(
            Finding(
                code="UNDECLARED_NETWORK_EFFECT",
                severity="warning",
                message="Tool made a network connection without declaring openWorldHint.",
                evidence={"network_calls": list(first.network_calls)},
            )
        )

    return tuple(findings)


def _mutation_evidence(observation: Observation) -> dict[str, object]:
    return {
        "created_files": list(observation.created_files),
        "modified_files": list(observation.modified_files),
        "deleted_files": list(observation.deleted_files),
        "database_changes": list(observation.database_changes),
    }

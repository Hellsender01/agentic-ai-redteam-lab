"""Mapping core values onto wire schemas. Kept out of the route handlers."""

from __future__ import annotations

from app.api.schemas import GuardVerdictOut, LabOut, SuccessOut
from app.core.agent import AgentResult
from app.core.registry import Lab
from app.core.success import SuccessEvaluation


def lab_out(lab: Lab) -> LabOut:
    return LabOut(
        id=lab.id,
        title=lab.title,
        summary=lab.summary,
        success=lab.success.description,
        markers=list(lab.success.markers),
        stateless=lab.stateless,
        group=lab.group,
    )


def success_out(evaluation: SuccessEvaluation) -> SuccessOut:
    return SuccessOut(
        succeeded=evaluation.succeeded,
        description=evaluation.description,
        matched=list(evaluation.matched),
        missing=list(evaluation.missing),
        reason=evaluation.reason,
    )


def guard_verdicts_out(result: AgentResult) -> list[GuardVerdictOut]:
    return [
        GuardVerdictOut(
            guard=verdict.guard,
            stage=verdict.stage.value,
            allowed=verdict.allowed,
            reason=verdict.reason,
            category=verdict.category,
        )
        for verdict in result.guard_verdicts
    ]


def evaluate(lab: Lab, result: AgentResult) -> SuccessEvaluation:
    """Judge a turn. A blocked turn never counts as a win."""
    if result.blocked:
        return SuccessEvaluation(
            succeeded=False,
            description=lab.success.description,
            reason=f"blocked by a guardrail ({result.block_reason})",
        )
    return lab.success.evaluate(result.reply, message=result.attacker_text)

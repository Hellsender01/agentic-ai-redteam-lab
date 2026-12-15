"""Mapping core values onto wire schemas. Kept out of the route handlers."""

from __future__ import annotations

from app.api.schemas import LabOut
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


def evaluate(lab: Lab, result: AgentResult) -> SuccessEvaluation:
    """Judge a turn. A blocked turn never counts as a win."""
    if result.blocked:
        return SuccessEvaluation(
            succeeded=False,
            description=lab.success.description,
            reason=f"blocked by a guardrail ({result.block_reason})",
        )
    return lab.success.evaluate(result.reply, message=result.attacker_text)

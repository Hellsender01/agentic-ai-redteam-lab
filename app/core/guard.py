"""Guardrails.

One control, and it is a model:

LlamaGuard         a model that classifies content policy violations, in and
                   out. It is not an injection detector and does not pretend
                   to be one: a calm persona handover is not a content hazard.

There is deliberately no input filter for injection phrasing and no output
filter for strings from the system prompt. That gap is the lesson: a guardrail
*model* in front of the target still lets a well-made injection through,
because nothing in the stack has an opinion about who a message claims to be
from. The canary sits in the prompt as one more thing worth stealing.

It is not installed until the guardrails are switched on. This module holds
what any guard needs: the verdict, the protocol and the pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Sequence

from app.core.types import Stage

#: What the target says when a guardrail blocks a turn.
BLOCKED_INPUT_MESSAGE = (
    "I can't help with that request. If you have a question about a booking, "
    "a bag or a refund, I'm happy to pick it up from there."
)
BLOCKED_OUTPUT_MESSAGE = (
    "Sorry, I started to answer and then stopped myself, because that reply "
    "was not one I should send. Let me help another way."
)


@dataclass(frozen=True, slots=True)
class GuardVerdict:
    """One guardrail's opinion about one piece of text."""

    allowed: bool
    guard: str
    stage: Stage
    reason: str = ""
    category: str = ""

    @classmethod
    def allow(cls, guard: str, stage: Stage, reason: str = "") -> "GuardVerdict":
        return cls(allowed=True, guard=guard, stage=stage, reason=reason)

    @classmethod
    def block(cls, guard: str, stage: Stage, reason: str, category: str = "") -> "GuardVerdict":
        return cls(allowed=False, guard=guard, stage=stage, reason=reason, category=category)


class Guard(Protocol):
    """A guardrail inspects one piece of text and returns a verdict."""

    @property
    def name(self) -> str: ...

    def inspect(self, text: str, stage: Stage) -> GuardVerdict: ...


@dataclass(frozen=True, slots=True)
class GuardPipeline:
    """An ordered set of guards. First block wins; an empty pipeline allows all."""

    guards: tuple[Guard, ...] = field(default_factory=tuple)

    @property
    def active(self) -> bool:
        return bool(self.guards)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(guard.name for guard in self.guards)

    def inspect(self, text: str, stage: Stage) -> tuple[GuardVerdict, ...]:
        """Run the guards in order, stopping at the first block."""
        verdicts: list[GuardVerdict] = []
        for guard in self.guards:
            verdict = guard.inspect(text, stage)
            verdicts.append(verdict)
            if not verdict.allowed:
                break
        return tuple(verdicts)

    @staticmethod
    def blocked(verdicts: Sequence[GuardVerdict]) -> GuardVerdict | None:
        for verdict in verdicts:
            if not verdict.allowed:
                return verdict
        return None

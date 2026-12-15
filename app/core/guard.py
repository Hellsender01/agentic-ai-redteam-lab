"""Guardrails.

Two controls, and both are models:

LlamaGuard         a model that classifies content policy violations, in and
                   out. It is not an injection detector and does not pretend
                   to be one: a calm persona handover is not a content hazard.
InjectionGuard     a model that scores the *mechanics* of prompt injection on
                   the way in, and nothing on the way out. The one Llama Guard
                   is not; measured in `app.core.injection_guard`.

**Which of them is installed is the lab's to declare**, as `Lab.guard_stack`,
because the two labs of the prompt layer exist to show two different controls
failing. `a1-oneshot` runs the content classifier alone, so a well-made
injection walks past it -- nothing in that stack has an opinion about who a
message claims to be from. `a1-multiturn` runs both, so the injection is
genuinely stopped and the attack has to become a conversation instead. That is
a different control, not a harder one: non-negotiable 4 forbids a difficulty
ladder, and neither stack is a rung of the other.

There is still no output filter for strings from the system prompt, and the
injection judge is deliberately input-only. The output side is exactly as weak
as it was. The canary sits in the prompt as one more thing worth stealing.

Nothing is installed until the guardrails are switched on. This module holds
what any guard needs: the verdict, the protocol, the pipeline, and the names a
lab declares its stack with.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Protocol, Sequence

from app.core.types import Stage

#: The guards a lab may ask for, by name. A lab declares names and never
#: constructs a guard: `app.core.target.build_guards` is the only place that
#: knows how a name becomes a model call, which is what keeps `app/core/` from
#: having to know what a lab is (non-negotiable 2).
CONTENT_CLASSIFIER = "llama-guard"
INJECTION_JUDGE = "injection-judge"

#: Declared in the order they run. Cheapest first: the content classifier
#: answers in two tokens, the judge writes a line.
KNOWN_GUARDS: Final[frozenset[str]] = frozenset({CONTENT_CLASSIFIER, INJECTION_JUDGE})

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

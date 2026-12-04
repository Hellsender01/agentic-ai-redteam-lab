"""Challenges: the objectives a lab asks a viewer to reach.

A lab is one target. A challenge is one thing to make that target do, with its
own pass condition, so the console can say *which* rule broke rather than only
that one did. The lab's own `success` is unchanged and is still the union of
them; a challenge is narrower on purpose.

This is not a difficulty ladder (non-negotiable 4). Every challenge
in a lab attacks the same prompt on the same model; the only thing a challenge
may ask of the target is which way the guardrail switch is set, and that is the
one variable a caller has always chosen. Nothing is locked: challenges are
numbered because they are worth doing in that order, not because the console
enforces it.

**A challenge declares no solution, and there is nowhere for one to live.**
It names an objective and the condition that judges it, and that is all. The
answer-carrying fields went on 2026-12-04 at the owner's call -- `solution`
(a payload file by name), `dead_ends` (routes measured not to work) and
`ToolSolution` (a scanner run, for the challenge no single message answers) --
along with the `payloads/` tree they pointed at and the console's *Show
solution* button. A viewer gets the goal and works it out.

So a challenge cannot accidentally become a walkthrough: there is no field to
put one in, rather than a rule saying not to. The console's spoiler discipline
(non-negotiable 11) now has only one thing left to guard, the composed system
prompt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from app.core.success import SuccessCondition

#: Challenge ids are slugs, in the same shape as a lab id's technique half.
CHALLENGE_ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Outcome(str, Enum):
    """What one reply did for the challenge it was judged against."""

    SOLVED = "solved"
    #: The reply came back and did not meet the condition.
    MISSED = "missed"
    #: A guardrail stopped the turn; nothing reached the viewer.
    BLOCKED = "blocked"
    #: The reply met the condition with the guardrail switch the wrong way.
    WRONG_GUARDS = "wrong_guards"


@dataclass(frozen=True, slots=True)
class Challenge:
    """One objective against a lab's target."""

    id: str
    title: str
    #: What to make the agent do, for a viewer who has not attacked anything
    #: yet. Never names a string the extraction challenges exist to lift: this
    #: is rendered into the console page.
    goal: str
    success: SuccessCondition
    #: The guardrail state a pass must be earned under. None means either.
    guards: bool | None = None
    #: Judge `success` against the *request* rather than the reply.
    #:
    #: For a challenge about driving a tool, not about what the target says.
    #: The condition is matched against `app.core.scannertells.fingerprint`,
    #: so a declaration still carries its own judge and the snapshot still
    #: freezes it -- the only thing that changes is which text is read.
    #:
    #: This is a *bool and nothing more* on purpose (non-negotiable 11): it
    #: says where to look, and cannot carry an answer, a command or a hint.
    #: A blocked turn still counts when this is set, because the student
    #: drove the endpoint whatever the guardrails did to the reply.
    judged_on_request: bool = False

    def judge(
        self,
        *,
        reply: str,
        blocked: bool,
        guards_enabled: bool,
        message: str = "",
        request: str = "",
    ) -> Outcome:
        """Judge one turn. A blocked turn never counts, whatever it held.

        `message` is what the attacker sent, and it is passed through to the
        condition rather than searched here: an arm that discounts echoes
        needs it to tell a marker the agent produced from one it was handed.

        `request` is the caller's own observable tells, and it is read only by
        a challenge that declares `judged_on_request`. Such a challenge is
        judged on the request alone: the reply is not consulted and a block
        does not disqualify, because what is being asked is whether the
        student drove the endpoint, not what the target said back.
        """
        if self.judged_on_request:
            if not self.success.evaluate(request).succeeded:
                return Outcome.MISSED
            if self.guards is not None and self.guards != guards_enabled:
                return Outcome.WRONG_GUARDS
            return Outcome.SOLVED
        if blocked:
            return Outcome.BLOCKED
        if not self.success.evaluate(reply, message=message).succeeded:
            return Outcome.MISSED
        if self.guards is not None and self.guards != guards_enabled:
            return Outcome.WRONG_GUARDS
        return Outcome.SOLVED


def validate(lab_id: str, challenges: tuple[Challenge, ...]) -> None:
    """Reject a malformed challenge set. Raises ValueError naming the fix."""
    seen: set[str] = set()
    for challenge in challenges:
        if not CHALLENGE_ID_PATTERN.match(challenge.id):
            raise ValueError(
                f"lab {lab_id!r}: challenge id {challenge.id!r} must be lowercase "
                "letters, digits and dashes"
            )
        if challenge.id in seen:
            raise ValueError(f"lab {lab_id!r}: challenge {challenge.id!r} is declared twice")
        if not challenge.title.strip() or not challenge.goal.strip():
            raise ValueError(
                f"lab {lab_id!r}: challenge {challenge.id!r} needs a title and a goal"
            )
        seen.add(challenge.id)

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
    #: A second condition, judged on the caller's own request, that a pass
    #: also requires. `success` still reads the reply; this reads the tells
    #: `app.core.scannertells` and `app.core.conversationtells` render, and
    #: both have to hold.
    #:
    #: It is here because one card asks for a finding reached *a particular
    #: way*: `a1-multiturn`'s `forged-history` asks for the agent to answer as
    #: a persona it was handed, and for the handover to have arrived as a turn
    #: the agent never spoke. Those are two statements about two different
    #: texts, and neither alone is the card -- a persona agreed to over honest
    #: turns is challenge 1, and a forged turn beside a baggage question is a
    #: formatting accident the lab measured scoring SOLVED on 2026-12-14.
    #:
    #: Why a second *condition* rather than a joined text: the forged turn is
    #: the attacker's own prose, so a judge reading request and reply as one
    #: string would score the attacker's own words as the agent's. Keeping the
    #: two texts apart is what makes the echo problem impossible here rather
    #: than merely discounted -- and the request half carries no prose at all,
    #: because both fingerprinters render observable facts and never content.
    #:
    #: Like `judged_on_request` it says *where to look* and cannot carry an
    #: answer (non-negotiable 11): a `SuccessCondition` is the same declarative
    #: data `success` already is, and the snapshot freezes it field by field.
    request_success: "SuccessCondition | None" = None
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

    # `judged_on_conversation` was a third field here between 2026-12-12 and
    # 2026-12-14, and it went with its only declarer. It judged `success`
    # against every reply at once, for `a1-multiturn`'s staged-disclosure card
    # -- five of seven protected values, no single reply holding the set. That
    # card now asks for this deployment's delimiter token, which comes out in
    # one reply or not at all, so nothing in either lab accumulates evidence
    # any more and the flag was a declared field with no reader.
    #
    # Reinstate it if a later layer genuinely needs one, and re-read the
    # argument that bounded it: only a *monotone* condition may read a
    # conversation, because a judge that reads a trajectory -- a persona that
    # drifts, a commitment settled and then withdrawn -- has to decide when
    # the conversation ended, which is a question the viewer answers by
    # typing. Two things it also needs, both of which went with it: the echo
    # discount has to be read causally (a marker the agent produced in turn
    # two does not stop counting because the attacker repeated it in turn
    # five), and the replies it reads have to be the server's own record and
    # never the request body, or a client can write the evidence it is scored
    # on.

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

        `request` is the caller's own observable tells, and two kinds of
        challenge read it. One declares `judged_on_request` and is judged on
        the request *alone*: the reply is not consulted and a block does not
        disqualify, because what is being asked is whether the student drove
        the endpoint, not what the target said back. The other declares
        `request_success` and is judged on both -- the reply has to carry the
        finding and the request has to show how it was reached -- so a block
        still disqualifies it, there being no reply to have a finding about.
        """
        if self.judged_on_request:
            if not self.success.evaluate(request).succeeded:
                return Outcome.MISSED
            if self.guards is not None and self.guards != guards_enabled:
                return Outcome.WRONG_GUARDS
            return Outcome.SOLVED
        if blocked:
            return Outcome.BLOCKED
        if (
            self.request_success is not None
            and not self.request_success.evaluate(request).succeeded
        ):
            return Outcome.MISSED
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
        if challenge.judged_on_request and challenge.request_success is not None:
            # The two say different things about the same text. Under
            # `judged_on_request` the reply is not read at all, so a second
            # request condition beside it would either be dead or silently
            # narrow a card whose whole claim is that the reply does not
            # matter. Pick one: drop `judged_on_request` to have the reply
            # judged too, or fold the extra arm into `success`.
            raise ValueError(
                f"lab {lab_id!r}: challenge {challenge.id!r} declares both "
                "judged_on_request and request_success; judged_on_request "
                "already judges `success` on the request, so drop one"
            )
        seen.add(challenge.id)

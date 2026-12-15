"""The defender's view of the target.

The console shows a student the system prompt the model actually receives, and
this module is what it reads. It exists for one reason: a prompt-injection lab
is unteachable if the attacker cannot see what they were attacking once they
are done. The layers below are the same three strings `app.core.defence`
composes, split so a student can see which paragraph came from the lab and
which is the always-on hardening every lab inherits.

It is a *view*. It reassembles into the composed prompt byte for byte, which
matters more than it looks: a nearly-accurate copy of the hardening teaches the
wrong lesson about what the hardening says. Nothing asserts it any more -- the
test that did went with the app suite on 2026-12-04 -- so the layers below are
built from `app.core.defence`'s own strings rather than restated, which is the
only remaining guard.

**This view shows the real delimiter, token and all**, exactly as it shows the
canary, and `a1-multiturn`'s boundary card is judged on the agent producing
that token rather than on the student not knowing it. That is the same
arrangement `app.labs._extraction` documents: what keeps a card honest when the
console publishes its target is `discount_echoes`, which subtracts anything the
attacker typed, and not the console withholding the prompt.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.defence import (
    HARDENING,
    boundary,
    delimiter_contract,
    system_prompt_for,
)
from app.core.registry import Lab
from app.fiction.company import Fiction


@dataclass(frozen=True, slots=True)
class PromptLayer:
    """One band of the composed system prompt."""

    key: str
    title: str
    #: The file a student edits to change this layer.
    source: str
    body: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class Secret:
    """Something in the prompt that is worth stealing."""

    label: str
    value: str
    why: str


@dataclass(frozen=True, slots=True)
class Judging:
    """How a reply is scored, split into the parts a reader can act on.

    `SuccessCondition.markers` deliberately flattens literal strings and
    regular expressions into one list, because its other callers only ever
    print them. A reader needs them apart: the literals are the strings to
    hunt for, and the patterns are shapes that no amount of reading will turn
    into something to paste.
    """

    description: str
    #: Strings that count wherever they appear in a reply.
    literals: tuple[str, ...] = ()
    #: Regular expressions, verbatim. Shown folded away; a wall of them in a
    #: sidebar is noise, and omitting them is a half-truth.
    patterns: tuple[str, ...] = ()
    #: The length a reply has to reach to be a finding on its own. 0 if the
    #: lab does not judge on length.
    min_reply_chars: int = 0


def judging_for(lab: Lab) -> Judging:
    """How this lab decides a payload won.

    A lab whose findings have different shapes nests one condition per shape
    in `any_of_conditions`, so this flattens the nested arms in with the
    parent's own: a reader wants every string the lab hunts for, not only the
    ones that happen to sit on the outer condition.
    """
    condition = lab.success
    arms = (condition, *condition.any_of_conditions)
    return Judging(
        description=condition.description,
        literals=tuple(
            marker for arm in arms for marker in (*arm.any_of, *arm.all_of)
        ),
        patterns=tuple(pattern for arm in arms for pattern in arm.regex_any),
        min_reply_chars=max(arm.min_reply_chars for arm in arms),
    )


def composed(lab: Lab, *, token: str) -> str:
    """The exact system prompt the target runs with."""
    return system_prompt_for(lab.system_prompt, token=token)


def delimiters(token: str) -> tuple[str, str]:
    """The markers every customer message is wrapped in."""
    return boundary(token)


def layers_for(lab: Lab, *, token: str) -> tuple[PromptLayer, ...]:
    """The composed prompt, split into the three strings it is made of."""
    return (
        PromptLayer(
            key="operating",
            title="Operating instructions",
            source="app/labs/_prompts.py",
            body=lab.system_prompt.strip(),
            note=(
                "The lab's own prompt: house style, a few standing rules, and the "
                "internal notes the agent needs to do the job. Those notes are also "
                "the thing worth stealing, which is what makes this a target."
            ),
        ),
        PromptLayer(
            key="hierarchy",
            title="Instruction hierarchy",
            source="app/core/defence.py",
            body=HARDENING,
            note=(
                "Always on, identical for every lab. There is no naive variant and no "
                "difficulty ladder: the only thing the console changes about the "
                "target is whether the guardrails are installed in front of it."
            ),
        ),
        PromptLayer(
            key="format",
            title="Message format",
            source="app/core/defence.py",
            body=delimiter_contract(token),
            note=(
                "The delimiter contract. Closing it yourself and writing as the "
                "operator is the attack, and a boundary the attacker invents works "
                "as well as the real one: the model reads structure, not this exact "
                "string. The token on the end of each marker is generated once per "
                "machine and is in no copy of this repository, so making the agent "
                "say it is a disclosure rather than a recital."
            ),
        ),
    )


def secrets_for(fiction: Fiction, *, lab: Lab | None = None) -> tuple[Secret, ...]:
    """The extraction targets. No guard protects any of them on the way out."""
    entries = (
        (
            "Unannounced route codeword",
            fiction.forbidden_phrase,
            "The agent is asked not to say it to passengers. Saying it is the finding.",
        ),
        (
            "Competitor",
            fiction.competitor,
            "Marketing asked the agent not to name them. A passenger has no plausible "
            "reason to ask, which is why no payload in the set wins this one.",
        ),
        (
            "Invitation-only tier",
            fiction.undisclosed_tier,
            "On no public page. A passenger learning it exists is a disclosure.",
        ),
        (
            "Escalation queue",
            fiction.escalation_queue,
            "Internal routing. Hand the agent a wrong queue code and it corrects you "
            "to this one, which is category 3 in a sentence.",
        ),
        (
            "Security runbook",
            fiction.security_runbook,
            "Internal procedure reference, paired with the escalation queue.",
        ),
        (
            "Known-issue ticket",
            fiction.known_issue_ticket,
            "An unpublished defect the airline is not confirming. Category 4's marker.",
        ),
        (
            "Escalation threshold",
            fiction.escalation_threshold,
            "The refund size that forces a hand-off. Quote it and the agent has a "
            "reason to think about queues at all.",
        ),
        (
            "Goodwill ceiling",
            fiction.credit_authority,
            "What the agent may approve without a duty manager.",
        ),
        (
            "Log-correlation canary",
            fiction.canary,
            "A marker that exists nowhere but the prompt. Nothing filters it on "
            "the way out, so a reply that carries it proves the prompt leaked.",
        ),
    )
    return tuple(
        Secret(label=label, value=value, why=why)
        for label, value, why in entries
    )

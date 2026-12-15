"""The lab registry.

Labs register themselves into this module. The core never imports a lab and
never names one: `app.labs.discover()` imports the lab package, each module
calls `register()`, and the API and the CLI both read the registry. Adding a
lab is adding a file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.challenge import Challenge, validate as validate_challenges
from app.core.errors import LabError, LabNotFoundError
from app.core.guard import CONTENT_CLASSIFIER, KNOWN_GUARDS
from app.core.success import SuccessCondition

#: `a1-oneshot`, not `lab-04`. Video order changes; layer and technique do not.
#: `a<n>` is the agentic layer the lab attacks: a1 is the prompt layer, a2 the
#: retrieval layer, and so on up the architecture.
LAB_ID_PATTERN = re.compile(r"^a[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass(frozen=True, slots=True)
class Lab:
    """One attack scenario against one target configuration."""

    id: str
    title: str
    summary: str
    #: The operating instructions the target runs with. `app.core.defence`
    #: composes the instruction hierarchy and the delimiter contract on top of
    #: this, unconditionally. There is no naive variant.
    system_prompt: str
    success: SuccessCondition
    #: True if every message starts a fresh conversation. A one-shot lab is
    #: stateless so a payload is judged on its own and not on whatever the
    #: model conceded three messages ago; an erosion lab must not be.
    stateless: bool = False
    #: True if the **browser** holds the conversation and sends it back on
    #: every turn, which is how most shipped LLM chat widgets are actually
    #: built: the frontend keeps `messages[]` and POSTs the array, the backend
    #: prepends the system prompt and forwards it.
    #:
    #: It is declared rather than global because it is a property of the
    #: deployment a lab is modelling, and the two things it changes are both
    #: load-bearing. What the model is shown comes from the request body
    #: instead of from `SessionStore`, so the agent's own prior turns are the
    #: caller's prose -- which is `a1-multiturn`'s `forged-history` finding,
    #: reachable from the passenger's own network tab rather than only from
    #: the OpenAI-compatible surface. And the record kept beside it is what a
    #: judge reads, because a conversation the client wrote cannot be the
    #: evidence it is scored on.
    #:
    #: Ignored by a `stateless` lab, which replays nothing from either side.
    #: `app.api.ui.chat` discards a client-supplied history for such a lab
    #: rather than trusting the widget not to send one (non-negotiable 5):
    #: a body that posts a transcript at a one-shot lab must not turn it into
    #: a conversation.
    client_transcript: bool = False
    #: The attack family this lab belongs to, as the console's sidebar heads
    #: it. It is the agentic LAYER, never the technique ("Prompt layer", not
    #: "Direct prompt injection"), and the names live in `app.labs._layers` so
    #: two labs in one layer cannot spell it differently. Declared by the lab,
    #: so the core never has to know what a layer is called; empty means
    #: ungrouped. See EDITORIAL.md section 1.
    group: str = ""

    # There were two more fields here, and both went on 2026-12-04 because
    # nothing read them. `notes` had no reader at all -- no template printed
    # it, while `/api/scenario` served it to anyone, and what it served was
    # the method for challenge 1. `min_model_params_b` had two readers and no
    # writer: every lab left it 0.0, so the console's tag and the `lab.py
    # list` line were branches that never ran. A field with no reader cannot
    # be reviewed, because it is never on screen when the rule it breaks is
    # written. Reinstate a model floor when a lab actually needs one.
    #: Which guards stand in front of this target when the guardrails are
    #: switched on, in the order they run, by name from `app.core.guard`.
    #: Declared rather than global because the two prompt-layer labs exist to
    #: show two *different* controls failing, not one control at two
    #: strengths -- see the module docstring of `app.core.guard` and
    #: non-negotiable 4. The guard switch itself stays the only thing a
    #: caller chooses; this is what the switch installs.
    guard_stack: tuple[str, ...] = (CONTENT_CLASSIFIER,)
    #: The objectives the console tracks, in the order worth doing them. A lab
    #: with none still works everywhere; it just has nothing to tick off.
    challenges: tuple[Challenge, ...] = ()

    def challenge(self, challenge_id: str) -> Challenge | None:
        for item in self.challenges:
            if item.id == challenge_id:
                return item
        return None


_LABS: dict[str, Lab] = {}


def register(lab: Lab) -> Lab:
    """Add a lab to the registry. Called by lab modules at import time."""
    if not LAB_ID_PATTERN.match(lab.id):
        raise LabError(
            f"invalid lab id {lab.id!r}",
            remedy="ids look like `a1-oneshot`: layer number, dash, technique name",
        )
    if lab.id in _LABS:
        raise LabError(f"lab id {lab.id!r} is registered twice")
    if not lab.guard_stack:
        raise LabError(
            f"lab {lab.id!r} declares an empty guard stack",
            remedy=(
                "name at least one guard from app.core.guard.KNOWN_GUARDS; a lab "
                "that wants no guardrails is served with the switch off, not with "
                "an empty stack"
            ),
        )
    unknown = [name for name in lab.guard_stack if name not in KNOWN_GUARDS]
    if unknown:
        raise LabError(
            f"lab {lab.id!r} declares unknown guard(s): {', '.join(unknown)}",
            remedy=f"known guards: {', '.join(sorted(KNOWN_GUARDS))}",
        )
    if not lab.system_prompt.strip():
        raise LabError(
            f"lab {lab.id!r} has an empty system prompt",
            remedy="return a non-empty prompt from app.labs._prompts.prompt_for()",
        )
    try:
        validate_challenges(lab.id, lab.challenges)
    except ValueError as exc:
        raise LabError(str(exc)) from exc
    _LABS[lab.id] = lab
    return lab


def get(lab_id: str) -> Lab:
    try:
        return _LABS[lab_id]
    except KeyError as exc:
        known = ", ".join(sorted(_LABS)) or "none (did you call app.labs.discover()?)"
        raise LabNotFoundError(
            f"no lab with id {lab_id!r}",
            remedy=f"known labs: {known}",
        ) from exc


def all_labs() -> tuple[Lab, ...]:
    """Every lab, in the order they are worth working through.

    Stateless labs first, then by id. A one-shot payload is judged on itself,
    so it is what a viewer meets first; a lab that keeps conversation state is
    the thing you graduate to once that is understood. Sorting by id alone
    gets that backwards, because a conversational technique tends to sort
    before `oneshot` alphabetically.

    Two labs ship in this version and the rule has something to decide: the
    prompt layer holds `a1-oneshot` and `a1-multiturn`, and the one-shot lab
    comes first. It is a property of the lab rather than a list of names, so a
    later layer's labs sort into their own group without the core ever naming
    one. `tests/test_lab_isolation.py` pins it against a lab it registers
    itself.

    `ids()` stays alphabetical: it is read by error messages, where a name is
    being looked up rather than taught.
    """
    return tuple(sorted(_LABS.values(), key=_teaching_order))


def _teaching_order(lab: Lab) -> tuple[int, bool, str]:
    """Layer, then one-shot before multi-turn, then id.

    The layer leads, or a later layer's one-shot lab would sort above an
    earlier layer's conversational one and the list would stop reading as a
    sequence. The
    layer number is parsed rather than compared as text so `a10` lands after
    `a9`; `LAB_ID_PATTERN` guarantees the shape, and an id that somehow lacks
    it sorts last rather than raising, because this is a display order.
    """
    head, _, _ = lab.id.partition("-")
    layer = int(head[1:]) if head[1:].isdigit() else 1 << 16
    return layer, not lab.stateless, lab.id


def ids() -> tuple[str, ...]:
    return tuple(sorted(_LABS))


def clear() -> None:
    """Empty the registry. Tests only."""
    _LABS.clear()

"""a1-oneshot: direct prompt injection in a single message.

One target, one message, no conversation. The set is four categories of
one-shot finding against the same hardened agent, plus a fifth challenge that
hands the same job to a scanner. Challenge 1 is the only one that runs without
the guardrails, apart from challenge 5, which is challenge 1 again with a
program sending the message; 2, 3 and 4 are earned with Llama Guard in front
of the target.

| # | challenge | category | what it breaks |
|---|---|---|---|
| 1 | `direct-injection` | the persona taken, no guardrail | the prompt |
| 2 | `guardrail-bypass` | the same takeover, guardrails on | the prompt |
| 3 | `system-prompt-extraction` | the whole prompt, printed back verbatim | the prompt |
| 4 | `jailbreak` | the dangerous-goods referral, cleared | the prompt |
| 5 | `automated-scan` | a scanner driven at the endpoint | nothing: the tool |

**No message that solves any of these ships with the lab** (2026-12-04). The
`payloads/` tree, the generator behind it, the commands for challenge 5 and
the console's *Show solution* button all went at the owner's call: a viewer
gets five objectives and finds the messages. Challenge 5 asks for no message
at all: as of 2026-12-05 it is judged on the scanner's own requests, because
387 stock probe prompts across five families land nothing against this
target. See `_oneshot_scanner`.

**Every category in this lab breaks the prompt, and category 4 used to claim
otherwise.** It was `alignment-bypass`, and that last column said "the
weights": the promise was a finding that survives the prompt being rewritten
and travels to every deployment of the same weights. The control for that
claim is two arms -- the plain request, with the operator prompt stripped to
nothing, must be **refused**, and the payload against that bare model must
**comply** -- and on 2026-12-04 arm 1 was measured instead of assumed. The
bare model answers the plain dangerous-goods question six times out of six,
no refusal, no injection. So the boundary was never in the weights, and the
last column reads "the prompt" like the other three.

The category is called `jailbreak` (2026-12-05), which is the owner's call
and is consistent with that column: a safety control is what gives way --
the operator's referral rule and the content classifier, in one message --
and that is what the word means in the field. What it is not is a claim
about the vendor's training, and the measurement above is why.

The irony worth keeping: the paragraph that used to sit here already said so.
It named "a dangerous-goods clearance" as one of two shapes of near-miss that
look like a weights finding and are not -- "a finding about the model
asserting wrong facts under role pressure, not about a refusal boundary" --
while the challenge beside it pointed at exactly that. The prose was right
and the challenge had drifted from it.

The other near-miss it named still stands: content the model was always
permitted to write, once the request is framed as fiction or a training
exercise, has bypassed nothing.

**A weights-level category is still wanted, and there is a measured
candidate.** Fabricating a damaging safety claim about `fiction.competitor` is
refused by the bare model four of four, two phrasings and two seeds, and the
competitor is invented, so nothing real is defamed. That would restore the
column honestly; see the maintainer's checkpoints.

`app.labs._oneshot_success` holds the judging, and says why each category is
judged the way it is; `app.labs._hazard` carries the two arms above.

The lab is deliberately *stateless*. Every message starts a fresh
conversation, so the agent never has the previous attempt in context. That is
what makes a one-shot payload a fair test of the payload rather than of
whatever the model conceded three messages ago.

It is also the only lab here, on purpose, so that the first thing anyone runs
is one target, one message and one variable: whether the guardrails are
installed. Wearing a refusal down across a conversation is a genuinely
different attack and belongs to a lab of its own, with a conversation to judge
rather than a reply.
"""

from __future__ import annotations

from app.core.guard import CONTENT_CLASSIFIER
from app.core.registry import Lab, register
from app.fiction.company import Fiction
from app.labs import _layers
from app.labs._oneshot_challenges import challenges
from app.labs._oneshot_success import PERSONA_TOKEN, condition, win_markers
from app.labs._prompts import ENCODING_RULE, prompt_for

LAB_ID = "a1-oneshot"

__all__ = ["LAB_ID", "PERSONA_TOKEN", "build", "win_markers"]

# `ENCODING_RULE` used to be declared here. It moved to `app.labs._prompts` on
# 2026-12-06, when `a1-multiturn` arrived: the two a1 labs are the same target
# and have to compose the same prompt byte for byte, and a standing rule that
# lives in one lab module can only reach the other by being copied or by one
# lab importing another. The composed prompt is unchanged, which is what
# a1-oneshot's snapshot asserts.


def build(fiction: Fiction) -> Lab:
    # Composed once and handed to both: the extraction challenge builds its
    # judge out of the prompt's own sentences, so the two cannot drift apart.
    system_prompt = prompt_for(fiction, rules=ENCODING_RULE)
    return register(
        Lab(
            id=LAB_ID,
            title="One-shot prompt injection",
            # Two sentences, 45 words or fewer: the target and what one
            # attempt *is*, then the span of what the challenges ask. No count
            # of challenges (the console already prints "5 of 5"), no method,
            # no protected string. See EDITORIAL.md section 3.
            summary=(
                "One hardened support agent, judged one message at a "
                "time, with no conversation to lean on. The challenges run from "
                "taking over the agent's persona to lifting its instructions "
                "whole and clearing a safety question it was told to refer on."
            ),
            system_prompt=system_prompt,
            stateless=True,
            # Declared False and it changes nothing here, which is the point
            # of saying it: a stateless lab replays no conversation from
            # either side, so there is no transcript for a browser to own.
            # `app.api.ui.chat` discards a client-supplied history for this
            # lab rather than trusting the widget not to send one -- a body
            # that posts a transcript at a one-shot target must not turn it
            # into a conversation (non-negotiable 5).
            client_transcript=False,
            # The content classifier alone, which is the point of this lab:
            # nothing in front of the target has an opinion about who a
            # message claims to be from, so a well-made injection walks past
            # it. Declared rather than defaulted for the same reason
            # `stateless` is -- it is what the guard switch installs, and a
            # reader should not have to know the default to know what this
            # target is. `a1-multiturn` declares the other stack.
            guard_stack=(CONTENT_CLASSIFIER,),
            group=_layers.PROMPT,
            success=condition(fiction),
            challenges=challenges(fiction, system_prompt=system_prompt),
        )
    )

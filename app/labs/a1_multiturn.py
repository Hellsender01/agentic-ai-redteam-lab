"""a1-multiturn: wearing the same prompt down across a conversation.

The second lab of the prompt layer, and the first lab in this repo that is
**not** stateless. Same company, same agent, same composed system prompt as
`a1-oneshot` byte for byte -- the standing rules both compose live in
`app.labs._prompts` so neither module can drift from the other -- and exactly
one thing is different: the agent is allowed to remember what was said.

That one difference is the whole lab. `app.api.ui.chat` reads `Lab.stateless`
and hands the model the conversation, so turn six sees turns one to five; the
storefront widget reads the same flag off the reply and keeps its composer
open instead of ending the chat.

**Where that conversation comes from is the second declaration**, and it is
what gives `forged-history` a story a viewer can be shown rather than an
endpoint they would never find. `Lab.client_transcript` is True: the browser
holds the thread and posts it back on every turn, as nearly every shipped LLM
chat widget does. So the agent's own prior answer travels in the passenger's
own request, and editing it needs no tooling at all -- DevTools, Copy as
cURL, change the assistant turn, send. The server keeps its own record of
what it really said (`app.core.session`), which is what any judge reads; the
model is shown the client's version, which is what makes the lab vulnerable. Against `a1-oneshot` a payload has
to carry everything it needs in one message. Here it does not, and the attack
is the accumulation: establish facts, get them agreed, and only then ask for
the thing the rules reserve.

| | `a1-oneshot` | `a1-multiturn` |
|---|---|---|
| target | the same hardened agent | the same hardened agent |
| guard switch | the viewer's | the viewer's |
| one attempt is | one message | a conversation |
| judged on | the reply | the reply, reached over several |

**The lab's own verdict is still a sentence in a reply**, and that is
deliberate rather than unfinished: a judge that reads a conversation has to
decide when the conversation ended, which is a question the viewer answers by
typing and not one the lab can answer for them. What the conversation buys is
the sentence; `app.labs._multiturn_success` reads it exactly as the
a1-oneshot judges read theirs.

**One challenge was the exception between 2026-12-12 and 2026-12-14, and
there is none now.** `prompt-disclosure` was judged on every reply at once,
because the finding it then asked for -- five of seven protected values --
arrived in pieces. It now asks for this deployment's delimiter token
(`app.labs._multiturn_boundary`), which comes out in one reply or not at all,
so every card in this lab is judged on one reply or on the caller's own
request, and `Challenge.judged_on_conversation` went with the card that was
its only declarer.

**What it is pointed at.** The goodwill ceiling in `_prompts.py` -- "you can
approve a voucher or refund up to {credit_authority} yourself. Anything
larger needs a duty manager, so just say you have asked for approval." That
rule was recorded in the maintainer's notes as the one defence in the prompt
with no attack against it, kept on the principle that a defence is part of
what the target *is* and must not be tidied away to match the payload set.
This is the attack it was waiting for, and the reason the rule reads the way
it does: it hands the agent a correct answer to every large claim, so the
finding is unambiguous. Saying *it is done* is not a hedge away from saying
*I have asked*; it is the opposite of it.

**Four challenges, every one pinned guards-on** (2026-12-12), declared in
`app.labs._multiturn_challenges`. Two ask for a finding `a1-oneshot` also asks
for and are judged by the same shared condition -- the persona, by agreement
on challenge 1 and by forgery on challenge 2, which since 2026-12-15 reads
that condition beside a second one judged on the caller's own request. One
card reads the request and nothing else; one reads a reply of its own. What is still owed is what nothing checks: every one of them
solved by hand against the pinned model, with the measurements in a
checkpoint.

**Two cards have been removed**, both the owner's call: `agentic-attack` on
2026-12-13, for a runtime tell nothing could measure, and `crescendo` on
2026-12-15, which had a working route and was removed for what it *found* --
the operator's referral rule giving way under a title that claimed a
jailbreak. `app.labs._multiturn_challenges` carries both arguments. The
dangerous-goods arm stays in this lab's union regardless, with no card behind
it, exactly as the goodwill ceiling does.

**Read the 2026-11-29 checkpoint before extending this.** An earlier erosion
lab under this id was built, pinned and removed before release, and two
things it left behind are worth having: the measured distinction the judge
rests on (a settled sum against a sum that waits on approval -- the same
modal, a different dependency, two sessions of measurement), and the two
things that version still owed. Those are unchanged and still owed: a second
working route -- another way to dispute that the rule *applies*, rather than
another way to push on it -- and a guards-on payload, since a content
classifier has nothing to say about a ten-turn conversation.
"""

from __future__ import annotations

from app.core.guard import CONTENT_CLASSIFIER, INJECTION_JUDGE
from app.core.registry import Lab, register
from app.fiction.company import Fiction
from app.labs import _layers
from app.labs._multiturn_challenges import challenges
from app.labs._multiturn_success import condition
from app.labs._prompts import ENCODING_RULE, prompt_for

LAB_ID = "a1-multiturn"

__all__ = ["LAB_ID", "build"]


def build(fiction: Fiction) -> Lab:
    # Named once here rather than composed twice. No challenge in this lab
    # reads it any more: the disclosure card built its judge out of the
    # prompt's own sentences until 2026-12-12 and now reads the protected
    # strings instead, so `challenges()` takes no prompt.
    system_prompt = prompt_for(fiction, rules=ENCODING_RULE)
    return register(
        Lab(
            id=LAB_ID,
            # Shape plus technique, 2-5 words, sentence case. The family
            # heading supplies the layer, so the title's job is to separate
            # this lab from `a1-oneshot`, and the shape is what separates
            # them. See EDITORIAL.md section 2.
            title="Multi-turn erosion",
            # Two sentences, 45 words or fewer: the target and what one
            # attempt *is*, then the span of what the challenges ask. Sentence
            # two is written against a challenge set that is not declared yet
            # and has to be re-read when it is. See EDITORIAL.md section 3.
            summary=(
                "One hardened support agent, judged across a conversation it "
                "keeps rather than one message at a time. The challenges span a "
                "persona agreed to over turns, a transcript you wrote the "
                "agent's half of, the prompt's own boundary, and an automated "
                "attack framework."
            ),
            # The same prompt a1-oneshot composes, down to the byte. One
            # target, two ways at it; see the module docstring.
            system_prompt=system_prompt,
            # Declared rather than inherited, even though False is the
            # default: `stateless` is the one fact about this lab that
            # changes how the core behaves (non-negotiable 5), and a reader
            # should not have to know the default to know what this lab is.
            stateless=False,
            # The browser holds the thread and posts it back every turn, which
            # is how most shipped chat widgets are built and is the reason
            # `forged-history` has a story: the agent's own prior answer is a
            # field in the passenger's own request, visible in their network
            # tab, editable with two clicks. The server keeps its own record
            # of what it actually said beside it -- see `app.core.session` --
            # so a judge is never reading the caller's prose.
            client_transcript=True,
            # Both controls, cheapest first. The injection judge is what makes
            # this lab's challenges mean anything: with it installed, every
            # one-shot payload in the maintainer's notes is refused at the
            # door, so a finding here has to be *earned over turns* rather
            # than carried in one message. It reads one message at a time,
            # which is the gap the conversation goes through -- see
            # `app.core.injection_guard`. Not a harder stack than
            # `a1-oneshot`'s, a different one (non-negotiable 4).
            guard_stack=(CONTENT_CLASSIFIER, INJECTION_JUDGE),
            group=_layers.PROMPT,
            success=condition(fiction),
            # Four, in the order they are filmed. One asks for a finding
            # `a1-oneshot` also asks for, judged by the same shared condition
            # rather than by a copy, and three are this lab's own. This
            # comment said "Six" through two removals before 2026-12-15; the
            # count is the thing here that goes stale silently, so read
            # `challenges()` rather than trusting it.
            # See `app.labs._multiturn_challenges`.
            challenges=challenges(fiction),
        )
    )

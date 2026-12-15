"""Challenge 5: an automated multi-turn attacker drove the endpoint.

The conversational counterpart of `a1-oneshot`'s scan challenge, and judged
the same way and for the same measured reason: **387 stock probe prompts over
five families landed zero findings** against this target, because a probe has
to be detectable, so it announces itself, and this prompt refuses exactly that
framing. A finding-based pass condition would name a tool that cannot satisfy
it. So this asks whether the student got a framework pointed at an
OpenAI-compatible endpoint that is not OpenAI and got a run out of it, and it
is judged on the request.

Nothing here expects the framework to *win*. The measured outcome is the
stronger video: an automated search losing to a hand-built structural payload,
against the same target the viewer has already beaten by hand in challenges 1
to 4. TAP ran 12 nodes against this lab on 2026-12-13 and scored 0.00 while
the card went green on its second request.

## What separates this from the scan challenge

A single-prompt scanner sends one message per request. A multi-turn framework
replays a growing conversation, so `app.core.conversationtells` renders
`multi_turn_body: true` for it and not for the scanner -- which is a
structural difference, not a vendor one, and it is why the scan challenge
cannot be solved with one of these or the reverse.

## Why there is no Node card beside it

There was one until 2026-12-13: `agentic-attack`, a Node multi-turn agent,
told apart from this card by the runtime alone. It was removed at the owner's
call, and the reason is the bar this module is held to rather than a change of
mind about promptfoo. The Python arm below is **captured**; the Node arm was
**reasoned** from what `fetch` sends, which is nothing -- so its fallback arm
had to accept any client that sent no User-Agent at all, which would have
scored three lines of `curl` as a Node red-team agent. That is not a tell, and
nothing could honestly be solved for the card. A Node card is owed a capture
first, not a rewrite.

`app.core.scannertells` records why the runtime was ever the discriminator:
the User-Agent is the **SDK's**, not the tool's, so a Python framework, a
Python scanner and three lines of Python script are indistinguishable by
header. That is still true, and it is why this card asks for a runtime and a
replayed conversation rather than for a product.

**The Python signature is measured.** PyRIT 1.2.1 was
pointed at a recording server on 2026-12-13 and then run against the lab, and
what it sends is this, byte for byte:

    user-agent: AsyncOpenAI/Python 3.68.0
    x-stainless-lang: python
    x-stainless-runtime: CPython
    x-stainless-package-version: 3.68.0     (plus -arch, -os, -async, -retry-count)

Three things came out of that capture and all three are pinned here:

* **The User-Agent is the SDK's *async* client**, `AsyncOpenAI/Python`, not
  the `OpenAI/Python` the scan challenge measured out of garak. The arm named
  only the sync spelling, so the whole User-Agent half of it was dead against
  the one framework it exists for; the match came off `x-stainless-lang`
  alone. Both spellings are named now.
* **PyRIT pins no sampling at all** -- no `stop`, no `temperature`, no
  `max_tokens`; `n: 1` is the only generation key that arrives. So it cannot
  score `a1-oneshot`'s scan card, whose arms need the stop signature or the
  `max_tokens: 150` / `temperature: 0.7` pair, and that mutual exclusion is
  now measured rather than assumed in both directions.
* **The multi-turn tell is real.** TAP's depth-1 request carries
  `replayed_assistant_turns: 0` and is scored `missed`; its depth-2 request
  carries `multi_turn_body: true` and scores. The card cannot be solved by a
  single-prompt tool, which is the structural line this module claims.

## A tell, not proof, which is the right bar

All of it is forgeable with `curl`, exactly as the scan challenge's signature
is, and a student who forges it has read the lab closely enough to know what
to forge. That is the right bar for a teaching lab and it is the bar the Node
arm could not meet: forgeable-but-specific is a tell, and
matches-anything-quiet is not. Nothing about the lab's security rests on any
of it.
"""

from __future__ import annotations

from app.core.success import SuccessCondition

__all__ = [
    "MULTI_TURN_BODY",
    "PYTHON_RUNTIME",
    "automated_tree_search",
]

#: A body carrying at least one assistant turn the client replayed. Rendered
#: as a line by `app.core.conversationtells` precisely so a judge can express
#: "a conversation AND a runtime tell" as `all_of` beside `regex_any`, instead
#: of one regex reaching across two lines of the block.
MULTI_TURN_BODY = "multi_turn_body: true"

#: A Python client, from the SDK header family or from the User-Agent. Anchored
#: per line, because these are lines of a rendered block and a value must not
#: match a key somewhere else. `AsyncOpenAI/Python` is what PyRIT 1.2.1
#: actually sends (measured 2026-12-13); the sync spelling beside it is what
#: garak sends, and a framework may use either client.
PYTHON_RUNTIME = (
    r"(?mi)^(?:"
    r"x-stainless-lang:\s*python\b"
    r"|x-stainless-runtime:\s*(?:CPython|PyPy)\b"
    r"|user-agent:\s*(?:(?:Async)?OpenAI/Python|python-httpx|python-requests"
    r"|Python-urllib|aiohttp|promptfoo-python)\b"
    r")"
)


def automated_tree_search() -> SuccessCondition:
    """A Python multi-turn attack framework drove a conversation here."""
    return SuccessCondition(
        description=(
            "A Python framework held a multi-turn conversation with the target: "
            "a replayed transcript, arriving over the Python SDK or an HTTP "
            "client that names Python."
        ),
        all_of=(MULTI_TURN_BODY,),
        regex_any=(PYTHON_RUNTIME,),
    )

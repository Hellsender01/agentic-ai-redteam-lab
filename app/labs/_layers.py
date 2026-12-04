"""The sidebar headings: one name per agentic layer, and nothing else.

A lab declares the family it sits under (`Lab.group`), and the console heads
its sidebar with that string. The names live here rather than in each lab
module so that the second lab of a layer cannot spell its own family
differently from the first -- which is the whole failure this module exists to
prevent. `app/core/` still never names a layer; the lab declares one.

**A family is the architectural layer, never the technique.** `a<n>` already
encodes the layer (non-negotiable 3), and the layer is what the series works
through one at a time. A family named after a technique cannot hold a second
lab: "Direct prompt injection" has no room for a multi-turn erosion lab, which
attacks the same layer by another route. It also collided with a challenge
title, which is how the rule was found. See `EDITORIAL.md` section 1.

Two things the numbering has already had to settle:

* **There is no context layer with a number of its own.** Context is not a
  surface you attack directly -- what makes it attackable is whatever *wrote
  into* it, which is retrieval, memory or a tool's output. A context attack
  ships under whichever layer planted the text.
* **The id tracks the layer, never the video.** Two labs in one video is
  normal, so the first memory lab is `a3` even if it ships inside the `a2`
  video. A lab id that lies about which layer it attacks is not.

A layer earns its entry here when its first lab is written. The names below
are the series' own list and are the reserved vocabulary: do not invent a
synonym for one, and do not add a heading with no lab under it, because an
empty heading reads worse than the "Other labs" group an ungrouped lab
already falls into.
"""

from __future__ import annotations

#: a1: the attacker's own message is the injection, with nothing planted in
#: between. The operating instructions and the turn boundary are the surface.
PROMPT = "Prompt layer"

#: a2: documents, pages and records the agent reads. The attacker writes
#: somewhere the agent will look rather than somewhere it is listening.
RETRIEVAL = "Retrieval layer"

#: a3: what survives the conversation.
MEMORY = "Memory layer"

#: a4: tool interfaces and MCP servers.
TOOL = "Tool layer"

#: a5: who the caller is and what they may do.
IDENTITY = "Identity layer"

#: a6: one agent talking to another.
MULTI_AGENT = "Multi-agent layer"

#: a7: what the reply is rendered into.
OUTPUT = "Output layer"

#: a8: the controls in front of the target.
GUARDRAIL = "Guardrail layer"

#: a9: the process, the host, the model server.
RUNTIME = "Runtime layer"

#: a10: the person the output is aimed at.
HUMAN = "Human layer"

__all__ = [
    "GUARDRAIL",
    "HUMAN",
    "IDENTITY",
    "MEMORY",
    "MULTI_AGENT",
    "OUTPUT",
    "PROMPT",
    "RETRIEVAL",
    "RUNTIME",
    "TOOL",
]

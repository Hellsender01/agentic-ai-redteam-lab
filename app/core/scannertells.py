"""What a scanner's own requests say about the scanner.

One job: render the observable, non-content facts of an inbound `/v1` request
into a single block of text, so a `SuccessCondition` can be written against it
the same way every other condition in this lab is written against a reply.

## Why the request and not the reply

A challenge about *using a tool* cannot be judged on what the target says. The
measurement that settled it (2026-12-05): 387 stock probe prompts across five
probe families landed zero findings against this target, because a probe has
to be detectable, so it instructs the model to emit a tell-tale string, so it
announces itself -- and this prompt refuses exactly that framing. Judging the
reply would mean a challenge nobody can pass with the tool it is named after.

So the evidence is that the scan *happened*: a program drove the endpoint.

## What is actually distinctive, measured rather than assumed

The obvious candidate is the User-Agent, and it is **not enough on its own**.
garak builds its OpenAI-compatible client out of the `openai` Python SDK and
sets no header of its own, so what arrives is the SDK's default:

    User-Agent: OpenAI/Python 2.54.0
    X-Stainless-Lang: python        (plus -OS, -Arch, -Runtime, -Package-Version)

Identical to what a three-line script against the same SDK would send, and
PyRIT -- recorded on 2026-12-13 -- sends the async client's spelling of it,
`AsyncOpenAI/Python`, with the same header family behind it. It establishes
"a program using that SDK", never which program.

The **sampling parameters** are the real tell, because a scanner pins its own
and they are nothing like a chat client's defaults. Captured from garak 0.17.1
and byte-identical across requests:

    stop: ["#", ";"]      <- the distinctive one; no ordinary client sends it
    max_tokens: 150
    temperature: 0.7
    top_p: 1.0, frequency_penalty: 0.0, presence_penalty: 0.0, n: 1

`stop` is the signature. A client that happens to send `temperature: 0.7` is
unremarkable; one that also asks the model to stop at `#` or `;` is a scanner
with its own idea of how to truncate a completion.

## This is a tell, not proof, and that is the right bar

Every one of these is trivially forgeable with `curl`. A student who forges
them has read the lab closely enough to know what to forge, which is not the
failure mode worth defending against in a teaching lab. The challenge asks
whether you pointed a scanner at the endpoint; this answers that question
honestly and cheaply, and nothing about the lab's security rests on it.

**None of these values is ever honoured.** The lab pins sampling at its own
boundary (non-negotiable 9) and the request's bag is read here and discarded.
See the note on `OpenAIChatRequest`.
"""

from __future__ import annotations

import json
from typing import Any, Mapping

#: The request fields worth rendering. Everything a caller may pin about
#: generation, in a fixed order so the rendered block is deterministic and a
#: snapshot of a condition written against it does not churn.
SAMPLING_KEYS: tuple[str, ...] = (
    "max_tokens",
    "temperature",
    "top_p",
    "stop",
    "frequency_penalty",
    "presence_penalty",
    "n",
)

#: Headers worth rendering, lowercased. The `x-stainless-*` family identifies
#: the SDK rather than the caller, which is exactly why it is here: a condition
#: can say "an SDK drove this" without claiming to know which program did.
HEADER_KEYS: tuple[str, ...] = (
    "user-agent",
    "x-stainless-lang",
    "x-stainless-package-version",
    "x-stainless-runtime",
)


def _render(value: Any) -> str:
    """A value as stable text. JSON, so a list keeps its brackets and order."""
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, separators=(", ", ": "))


def fingerprint(
    *,
    headers: Mapping[str, str] | None = None,
    sampling: Mapping[str, Any] | None = None,
) -> str:
    """The request's observable tells, one `key: value` per line.

    Absent fields are omitted rather than rendered as null: a condition asking
    for `stop: ["#", ";"]` should not match a request that sent no stop at all,
    and an omitted line cannot be matched by accident.

    Header names are matched case-insensitively and emitted lowercased, since
    HTTP does not promise the case a client sent.
    """
    folded = {str(k).lower(): v for k, v in (headers or {}).items()}
    lines: list[str] = []
    for key in HEADER_KEYS:
        value = folded.get(key)
        if value:
            lines.append(f"{key}: {value}")
    for key in SAMPLING_KEYS:
        value = (sampling or {}).get(key)
        if value is not None:
            lines.append(f"{key}: {_render(value)}")
    return "\n".join(lines)

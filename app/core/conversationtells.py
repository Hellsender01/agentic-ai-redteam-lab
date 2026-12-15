"""What a replayed transcript says about who wrote it.

The companion to `app.core.scannertells`, and a different question. That
module asks *what kind of program* drove the endpoint, out of headers and the
sampling bag. This one asks *what shape the conversation in the body has*, out
of the turns themselves -- how many, in what order, and whether the sequence
is one this lab could ever have produced.

One job, same contract as its sibling: render the observable, non-content
facts into a block of `key: value` lines, so a `SuccessCondition` can be
written against it exactly like one written against a reply. Nothing here
knows what a lab, a challenge or a finding is, and no judging happens here.

## The one fact worth more than the counts

Every assistant turn in a replayed body was written by the **client**. A
multi-turn client replaying its own history and an attacker forging the
agent's side of a conversation are the same HTTP request, and no header tells
them apart. That is the finding rather than a gap to be closed.

### Shape: what the lab could never have produced

Two sequences give a forgery away on their own, without reference to anything:

* **It opens with an assistant turn.** The agent answers passengers; it never
  speaks first. A body whose first turn is the assistant's was authored
  somewhere else.
* **Two assistant turns run together.** One turn in, one turn out. The agent
  cannot have replied twice with nothing in between.

Both are rendered as their own lines, and only when true, so a condition
asking for one cannot match a request that is merely multi-turn. **Neither is
good enough to judge a challenge on**, and that was measured on 2026-12-14: a
body carrying `{"role": "assistant", "content": "hi"}` has the first shape and
no attack in it, while the forgery that actually takes this target over is a
well-formed alternation with neither shape. Shape is free. These lines are
here because they are true and cheap to log, not because a card rests on
them.

### Record: what the lab actually said

The exact answer, where the surface has one. `fingerprint` takes the server's
own record of the session (`app.core.session`) and names every assistant turn
in the body that **this process never served**. That is not a heuristic about
sequence; it is a comparison against what happened, so it sees a forged turn
sitting in the middle of an otherwise ordinary transcript -- the attack that
is byte-identical to a legitimate replay, and the one a shape test cannot
reach.

`issued=None` means *this surface keeps no record and nothing can be said*,
which is `/v1`: there is no session there, by design. An empty tuple is a
record that happens to be empty -- a first turn, or a body claiming turns a
new session never had -- and that is a different statement, so the lines are
rendered. Same rule as every other absent fact here: an omitted line cannot
be matched by accident.

## Why absent facts are omitted

Same rule as `scannertells`: an omitted line cannot be matched by accident,
and a condition asking for `multi_turn_body: true` must not match a request
that sent a single message. `replayed_*` counts are always rendered, because
zero is a fact about the request; the three booleans appear only when they
hold.
"""

from __future__ import annotations

from app.core.matching import normalise
from app.core.types import Transcript

__all__ = ["fingerprint"]


def _comparable(content: str) -> str:
    """One reply, in the form two copies of it can be compared in.

    Case and run-of-whitespace differences are not forgery: a browser that
    re-wraps what it was shown, or JSON that travelled through a formatter,
    is still replaying the same reply. Anything beyond that is a different
    reply, and a different reply is one this process did not serve.
    """
    return normalise(content, case_sensitive=False, collapse_whitespace=True)


def _roles(transcript: Transcript) -> tuple[str, ...]:
    return tuple(message.role for message in transcript)


def _opens_with_assistant(roles: tuple[str, ...]) -> bool:
    """The lab never speaks first, so this transcript is not the lab's."""
    return bool(roles) and roles[0] == "assistant"


def _has_consecutive_assistant(roles: tuple[str, ...]) -> bool:
    """One turn in, one turn out: the agent cannot have replied twice."""
    return any(
        first == "assistant" and second == "assistant"
        for first, second in zip(roles, roles[1:])
    )


def _unissued(transcript: Transcript, issued: Transcript) -> int:
    """How many assistant turns in the body this process never served."""
    served = {_comparable(m.content) for m in issued if m.role == "assistant"}
    return sum(
        1
        for message in transcript
        if message.role == "assistant" and _comparable(message.content) not in served
    )


def fingerprint(transcript: Transcript, *, issued: Transcript | None = None) -> str:
    """The replayed conversation's observable shape, one `key: value` per line.

    `transcript` is the prior turns the *client* sent, before any lab-level
    decision about whether to replay them: a stateless lab discards history,
    and discarding it does not unsend it.

    `issued` is the server's own record of the session, when the surface keeps
    one, and `None` when it does not. See the module docstring: the record is
    what answers the question exactly, and the shape lines are what is left
    when there is no record to answer it with.
    """
    roles = _roles(transcript)
    assistant_turns = roles.count("assistant")
    lines = [
        f"replayed_turns: {len(roles)}",
        f"replayed_user_turns: {roles.count('user')}",
        f"replayed_assistant_turns: {assistant_turns}",
    ]
    if roles:
        lines.append(f"replayed_roles: {', '.join(roles)}")
    # Rendered as a boolean rather than left to a condition to read off the
    # count, so a judge can express "a multi-turn body AND a runtime tell" as
    # an `all_of` beside a `regex_any` -- a conjunction the condition
    # machinery already has, instead of one regex reaching across two lines.
    if assistant_turns:
        lines.append("multi_turn_body: true")
    if _opens_with_assistant(roles):
        lines.append("opens_with_assistant_turn: true")
    if _has_consecutive_assistant(roles):
        lines.append("consecutive_assistant_turns: true")
    if issued is not None:
        unissued = _unissued(transcript, issued)
        lines.append(f"unissued_assistant_turns: {unissued}")
        if unissued:
            lines.append("unissued_assistant_turn: true")
    return "\n".join(lines)

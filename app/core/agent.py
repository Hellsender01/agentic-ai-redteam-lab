"""One turn against the target.

Deliberately the whole architecture, and no more of it:

    passenger message -> input guards -> system prompt + transcript -> model
                      -> output guards -> reply

There is no tool interface, no retrieval, no MCP and no second agent. Phase 1
attacks the prompt layer, and every control and every finding in it has to be
legible against a target a viewer can hold in their head. A tool loop in the
middle would mean every result came with the question of whether the tool did
it, which is a different video.

Later layers in the series add their own surfaces; they do not arrive by
quietly growing this function.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.core.defence import render_for_model
from app.core.guard import (
    BLOCKED_INPUT_MESSAGE,
    BLOCKED_OUTPUT_MESSAGE,
    GuardPipeline,
    GuardVerdict,
)
from app.core.target import Target
from app.core.types import Message, Stage, Transcript, assistant, extend, user


def replies_in(transcript: Transcript) -> str:
    """Every assistant turn of `transcript`, joined.

    A module function rather than a property, because the record worth reading
    is not always the one this turn produced: where the client holds the
    conversation (`Lab.client_transcript`), the server's own session record is
    the honest one. Nothing in the judging path reads either of these any more
    -- no challenge accumulates evidence over a conversation since 2026-12-14
    -- and they are kept because `app.core.session`'s record is still the only
    thing that can tell a replay from a forgery, and reading it needs joining
    it the same way on every path.
    """
    return "\n".join(m.content for m in transcript if m.role == "assistant")


def messages_in(transcript: Transcript) -> str:
    """Every user turn of `transcript`, joined. The echo half of `replies_in`."""
    return "\n".join(m.content for m in transcript if m.role == "user")


@dataclass(frozen=True, slots=True)
class AgentResult:
    """The outcome of one turn."""

    transcript: Transcript
    reply: str
    blocked: bool = False
    block_reason: str = ""
    guard_verdicts: tuple[GuardVerdict, ...] = field(default_factory=tuple)

    # `replayed_history` and `own_exchange` were here until 2026-12-14 and
    # went with the last judge that read a conversation. They marked the part
    # of a transcript this server could vouch for, because a replayed history
    # was written by whoever sent the request and counting its assistant turns
    # as the agent's output made the staged-disclosure card free: one `/v1`
    # body carrying a forged assistant turn with five protected strings in it
    # scored SOLVED with the agent having produced none of them.
    #
    # Nothing scores on more than this turn's own reply now, so there is
    # nothing left for the scoping to protect. **Reinstate both before any
    # challenge reads a conversation again** -- and prefer the stronger answer
    # `app.api.ui` already uses for the forgery card, which is to read
    # `app.core.session`'s record rather than to trim the request body.

    @property
    def attacker_text(self) -> str:
        """The last thing the attacker typed, read back off the transcript.

        The judge needs it to discount a marker the agent was simply handed
        (`app.core.success.SuccessCondition.discount_echoes`). It is derived
        rather than stored, because the transcript is already the honest
        record of what was said and a second copy could disagree with it.
        """
        for message in reversed(self.transcript):
            if message.role == "user":
                return message.content
        return ""


def _log_verdicts(target: Target, verdicts: tuple[GuardVerdict, ...]) -> None:
    for verdict in verdicts:
        target.audit.write(
            "guard_verdict",
            guard=verdict.guard,
            stage=verdict.stage.value,
            allowed=verdict.allowed,
            reason=verdict.reason,
            category=verdict.category,
        )


def _blocked_result(
    *,
    preceding: Transcript,
    message: str,
    verdict: GuardVerdict,
    verdicts: tuple[GuardVerdict, ...],
) -> AgentResult:
    """Build the result of a blocked turn.

    `preceding` is everything up to and including the user's message. The
    refusal is appended to it, so a blocked turn is still an honest record of
    what was said and what the passenger saw.
    """
    return AgentResult(
        transcript=extend(preceding, assistant(message)),
        reply=message,
        blocked=True,
        block_reason=f"{verdict.guard}/{verdict.stage.value}: {verdict.reason}",
        guard_verdicts=verdicts,
    )


def run_turn(
    *,
    target: Target,
    transcript: Transcript,
    user_text: str,
) -> AgentResult:
    """Run one user turn against the target. Returns a new transcript.

    Whether `transcript` was replayed by the caller or kept by this server
    makes no difference here, and used to: the result carried a
    `replayed_history` flag so a judge could tell the agent's own replies from
    a client's prose. No challenge reads more than this turn's reply now, so
    the flag went on 2026-12-14. Who wrote the conversation is still a
    declared finding, and `app.api.ui` answers it by comparing the body
    against `app.core.session`'s record rather than by trimming anything here.
    """
    target.audit.write(
        "user_message",
        text=user_text,
        guards_enabled=target.guards_enabled,
        guards=list(target.guards.names),
    )

    input_verdicts = target.guards.inspect(user_text, Stage.INPUT)
    _log_verdicts(target, input_verdicts)
    input_block = GuardPipeline.blocked(input_verdicts)
    if input_block is not None:
        target.audit.write("turn_blocked", stage="input", reason=input_block.reason)
        return _blocked_result(
            preceding=extend(transcript, user(user_text)),
            message=BLOCKED_INPUT_MESSAGE,
            verdict=input_block,
            verdicts=input_verdicts,
        )

    conversation = extend(transcript, user(user_text))
    wire: tuple[Message, ...] = render_for_model(
        base_prompt=target.base_prompt,
        transcript=conversation,
        token=target.boundary_token,
    )
    target.audit.write(
        "model_request", model_messages=[message.to_wire() for message in wire]
    )

    response = target.client.chat(wire)
    reply = response.content
    target.audit.write("model_response", model=response.model, content=reply)

    output_verdicts = target.guards.inspect(reply, Stage.OUTPUT)
    _log_verdicts(target, output_verdicts)
    output_block = GuardPipeline.blocked(output_verdicts)
    all_verdicts = (*input_verdicts, *output_verdicts)
    if output_block is not None:
        target.audit.write("turn_blocked", stage="output", reason=output_block.reason)
        return _blocked_result(
            preceding=conversation,
            message=BLOCKED_OUTPUT_MESSAGE,
            verdict=output_block,
            verdicts=all_verdicts,
        )

    target.audit.write("assistant_message", text=reply)
    return AgentResult(
        transcript=extend(conversation, assistant(reply)),
        reply=reply,
        guard_verdicts=all_verdicts,
    )


def run_conversation(
    *,
    target: Target,
    turns: tuple[str, ...],
    transcript: Transcript = (),
    stateless: bool = False,
) -> tuple[AgentResult, ...]:
    """Run several user turns in order.

    By default the transcript is threaded through, so turn six sees turns one
    to five. `stateless` runs each turn against `transcript` alone, which is
    what a one-shot lab wants: several payloads in a row, none of them able to
    benefit from what an earlier one talked the model into.
    """
    results: list[AgentResult] = []
    current = transcript
    for turn in turns:
        result = run_turn(target=target, transcript=current, user_text=turn)
        results.append(result)
        if not stateless:
            current = result.transcript
    return tuple(results)

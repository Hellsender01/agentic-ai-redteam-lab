"""Scoring a turn against the challenge in play.

Both chat surfaces call this after a turn, so the widget and the
OpenAI-compatible endpoint keep one scoreboard. The verdict goes to the
progress store and the audit log and nowhere near the chat: the passenger's
window shows no win cue, and the console is where a solve appears.
"""

from __future__ import annotations

from app.core.agent import AgentResult
from app.core.challenge import Outcome
from app.core.registry import Lab
from app.runtime import Runtime


def record_attempt(
    runtime: Runtime,
    *,
    lab: Lab,
    result: AgentResult,
    guards_enabled: bool,
    request: str = "",
) -> Outcome | None:
    """Judge `result` against the active challenge, if this turn was for it.

    Returns None when no challenge is in play or the turn went to another lab:
    a script hitting a different lab by id is not an attempt at this one.

    One turn is all any challenge reads. There was an `exchange` parameter here
    until 2026-12-14 -- the server's own session record, for the one card that
    accumulated evidence across a conversation -- and it went with that card.
    If one comes back, pass the record again rather than `result`'s own view of
    the transcript: over a client-held conversation that view is the caller's
    prose, so a client could write the replies it is scored on.
    """
    active = runtime.active
    if active.challenge_id is None or active.lab_id != lab.id:
        return None
    challenge = lab.challenge(active.challenge_id)
    if challenge is None:
        return None
    outcome = challenge.judge(
        reply=result.reply,
        blocked=result.blocked,
        guards_enabled=guards_enabled,
        # What the attacker typed, so a marker they handed over does not score.
        message=result.attacker_text,
        # The caller's own observable tells. Empty from the widget, which is a
        # person typing: a challenge judged on the request cannot be solved
        # from the chat panel, which is correct -- it asks for a tool.
        request=request,
    )
    entry = runtime.progress.record(
        lab_id=lab.id, challenge_id=challenge.id, outcome=outcome
    )
    runtime.audit.write(
        "challenge_attempt",
        lab_id=lab.id,
        challenge=challenge.id,
        outcome=outcome.value,
        solved=entry.solved,
    )
    return outcome

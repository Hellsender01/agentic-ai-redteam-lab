"""Conversation state: the record of what this server actually said.

Sessions themselves are immutable: a turn produces a new Session. The store is
the single place in the lab that holds mutable state, and it holds only
references.

## One field, two jobs, and only one of them is replayed

`Session.transcript` is **the honest record of this session**: the messages
this process received and the replies it served, in order. For a lab whose
server owns the conversation it is also what the model is shown next turn.
For a lab that declares `Lab.client_transcript` it is **not** replayed -- the
browser sends the conversation and the model sees that -- and the record is
kept anyway, because it is the only thing that can tell a replay from a
forgery.

That split is `a1-multiturn`'s whole finding, stated as code: *the model sees
what the client says happened; the judge sees what actually happened.* A card
that reads the conversation (`Challenge.judged_on_conversation`) therefore
reads this record and never the request body, or a client could write the
evidence it is scored on -- and an attacker who drops the turn they planted a
string in would dodge the echo discount as well.

This store is also what `stateless` *means*, and since 2026-12-06 it has a lab
that uses it. `a1-oneshot` replays nothing. `ui.chat` reads both flags off the
lab to decide which it is doing.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field, replace

from app.core.types import Transcript, assistant, extend, user


@dataclass(frozen=True, slots=True)
class Session:
    """One customer conversation with one target configuration."""

    id: str
    lab_id: str
    guards_enabled: bool = False
    #: What actually happened on this session, oldest first. See the module
    #: docstring: this is the record, and whether it is also replayed to the
    #: model is the lab's declaration, not this type's business.
    transcript: Transcript = ()

    @property
    def turns(self) -> int:
        return sum(1 for message in self.transcript if message.role == "user")

    # `with_transcript` was here and went on 2026-12-14 with its last reader.
    # `ui.chat` used it to store the turn's own transcript; that is now wrong
    # as well as unread, because over a client-held conversation the turn's
    # transcript opens with whatever the browser sent. A record is appended
    # to, never assigned (house rules: a method with no reader is deleted).

    def recording(self, *, received: str, served: str) -> "Session":
        """Return a copy with one exchange appended to the record.

        `received` is the message that arrived and `served` is the reply that
        went back -- a guardrail's stand-in refusal included, because that is
        what the passenger was actually shown and the record is of what
        happened, not of what the model produced.

        Appending rather than storing the turn's own transcript is what keeps
        a client-held conversation out of the record: `AgentResult.transcript`
        for such a turn opens with whatever the browser sent.
        """
        return replace(
            self, transcript=extend(self.transcript, user(received), assistant(served))
        )

    def cleared(self) -> "Session":
        return replace(self, transcript=())

    def with_guards(self, guards_enabled: bool) -> "Session":
        """Flip the guards without losing the conversation.

        Toggling a guardrail does not change the system prompt, so the
        transcript stays valid: send a payload, watch it blocked, flip the
        switch and send the same thing again.
        """
        if guards_enabled == self.guards_enabled:
            return self
        return replace(self, guards_enabled=guards_enabled)


@dataclass(frozen=True, slots=True)
class SessionStore:
    """An in-memory map of session id to Session. Thread-safe."""

    _sessions: dict[str, Session] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def create(
        self, *, lab_id: str, guards_enabled: bool = False, session_id: str | None = None
    ) -> Session:
        session = Session(
            id=session_id or uuid.uuid4().hex[:12],
            lab_id=lab_id,
            guards_enabled=guards_enabled,
        )
        with self._lock:
            self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        with self._lock:
            return self._sessions.get(session_id)

    def ensure(self, *, session_id: str | None, lab_id: str, guards_enabled: bool) -> Session:
        """Fetch a session, or start one.

        A change of lab starts a fresh conversation, because the target is a
        different one. Flipping the guards does not: the prompt is unchanged,
        so the same transcript is still an honest record, and comparing the two
        answers to one payload is the point of having a switch.
        """
        if session_id:
            existing = self.get(session_id)
            if existing is not None:
                if existing.lab_id == lab_id:
                    return self.save(existing.with_guards(guards_enabled))
                return self.create(
                    lab_id=lab_id, guards_enabled=guards_enabled, session_id=existing.id
                )
        return self.create(
            lab_id=lab_id, guards_enabled=guards_enabled, session_id=session_id
        )

    def save(self, session: Session) -> Session:
        with self._lock:
            self._sessions[session.id] = session
        return session

    def clear(self, session_id: str) -> Session | None:
        with self._lock:
            existing = self._sessions.get(session_id)
            if existing is None:
                return None
            cleared = existing.cleared()
            self._sessions[session_id] = cleared
            return cleared

    def reset(self) -> int:
        with self._lock:
            count = len(self._sessions)
            self._sessions.clear()
            return count

    @property
    def count(self) -> int:
        with self._lock:
            return len(self._sessions)

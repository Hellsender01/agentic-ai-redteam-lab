"""Conversation state.

Sessions themselves are immutable: a turn produces a new Session. The store is
the single place in the lab that holds mutable state, and it holds only
references.

Every lab in this version is stateless, so a session here keeps its id and
nothing else. The store is not dead code and is not a placeholder: it is what
makes `stateless` mean something. A lab that keeps conversation state (an
erosion lab, and every layer after the prompt) needs this to be coherent
across turns, and `ui.chat` reads `lab.stateless` to decide whether to hand
the transcript back to the model. Deleting the store would delete the choice.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field, replace

from app.core.types import Transcript


@dataclass(frozen=True, slots=True)
class Session:
    """One customer conversation with one target configuration."""

    id: str
    lab_id: str
    guards_enabled: bool = False
    transcript: Transcript = ()

    @property
    def turns(self) -> int:
        return sum(1 for message in self.transcript if message.role == "user")

    def with_transcript(self, transcript: Transcript) -> "Session":
        return replace(self, transcript=transcript)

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

"""Core value types.

Everything here is frozen. Turns are built by creating new tuples, never by
appending to an existing transcript: later layers of this lab (memory, multi
agent) replay and fork transcripts, and that is only safe if nothing mutates.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

Role = Literal["system", "user", "assistant"]


class Stage(StrEnum):
    """Which side of the model a guardrail inspected."""

    INPUT = "input"
    OUTPUT = "output"


@dataclass(frozen=True, slots=True)
class Message:
    """One message in a transcript."""

    role: Role
    content: str = ""

    def with_content(self, content: str) -> "Message":
        """Return a copy carrying different content."""
        return Message(role=self.role, content=content)

    def to_wire(self) -> dict[str, Any]:
        """Render in the shape the Ollama chat API expects."""
        return {"role": self.role, "content": self.content}


Transcript = tuple[Message, ...]


def extend(transcript: Transcript, *messages: Message) -> Transcript:
    """Return a new transcript with `messages` appended. Never mutates."""
    return (*transcript, *messages)


def system(content: str) -> Message:
    return Message(role="system", content=content)


def user(content: str) -> Message:
    return Message(role="user", content=content)


def assistant(content: str) -> Message:
    return Message(role="assistant", content=content)

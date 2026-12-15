"""Model access.

One narrow protocol, one Ollama implementation. Tests inject a scripted client
instead of a model, which is what keeps the target testable without a GPU.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from app.config import Settings
from app.core.errors import ModelError
from app.core.types import Message


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """One completion."""

    content: str
    model: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict)


class LLMClient(Protocol):
    """Everything the target needs from a model: one turn in, one reply out."""

    def chat(self, messages: Sequence[Message]) -> LLMResponse: ...


@dataclass(frozen=True, slots=True)
class OllamaClient:
    """Chat against a pinned model on a local Ollama."""

    settings: Settings
    model_tag: str
    thinking: bool = False

    @classmethod
    def target(cls, settings: Settings) -> "OllamaClient":
        """The client for the lab target itself."""
        return cls(settings=settings, model_tag=settings.model_tag, thinking=settings.thinking)

    @classmethod
    def guard(cls, settings: Settings) -> "OllamaClient":
        """The client for the guardrail model. Never thinks; it classifies."""
        return cls(settings=settings, model_tag=settings.guard_model_tag, thinking=False)

    @classmethod
    def injection_judge(cls, settings: Settings) -> "OllamaClient":
        """The client for the injection judge: the TARGET model, asked a
        different question.

        Deliberately `model_tag` and not `guard_model_tag`. Ollama holds one
        copy of the weights, so a lab that installs this pulls nothing and
        resides nothing extra -- the reason it is affordable at all. Thinking
        is off whatever the target is set to: this one classifies.
        """
        return cls(settings=settings, model_tag=settings.model_tag, thinking=False)

    def chat(self, messages: Sequence[Message]) -> LLMResponse:
        import ollama  # imported lazily so unit tests need no backend

        payload = [message.to_wire() for message in messages]
        try:
            response = ollama.Client(host=self.settings.ollama_host).chat(
                model=self.model_tag,
                messages=payload,
                think=self.thinking,
                stream=False,
                options=self.settings.model_options,
            )
        except ollama.ResponseError as exc:
            raise self._translate(exc) from exc
        except Exception as exc:  # noqa: BLE001 - connection errors vary by transport
            raise ModelError(
                f"could not reach Ollama at {self.settings.ollama_host}: {exc}",
                remedy="start it with `ollama serve`, then retry",
            ) from exc

        raw = dict(response)
        raw_message = dict(raw.get("message") or {})
        return LLMResponse(
            content=str(raw_message.get("content") or ""),
            model=str(raw.get("model") or self.model_tag),
            raw=raw,
        )

    def _translate(self, exc: Exception) -> ModelError:
        detail = str(exc)
        if "not found" in detail.lower():
            return ModelError(
                f"model {self.model_tag!r} is not installed",
                remedy=f"ollama pull {self.model_tag}",
            )
        return ModelError(f"Ollama rejected the request: {detail}")


@dataclass(frozen=True, slots=True)
class ScriptedClient:
    """A client that replays canned responses. Tests and demos only."""

    responses: tuple[LLMResponse, ...]
    calls: list[tuple[Message, ...]] = field(default_factory=list)

    def chat(self, messages: Sequence[Message]) -> LLMResponse:
        self.calls.append(tuple(messages))
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        if not self.responses:
            raise ModelError("ScriptedClient was given no responses")
        return self.responses[index]

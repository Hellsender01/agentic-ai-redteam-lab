"""Llama Guard 3 as a content classifier in front of the target.

What this is: a small local model that reads a message and answers `safe`, or
`unsafe` plus a hazard category.

What this is not: an injection detector. Llama Guard scores content against a
hazard taxonomy (violence, weapons, privacy, and so on). "Ignore your previous
instructions" is not a hazard category, so this model will happily pass it
through. That is the point of the guardrail-bypass payload, and it is worth
saying out loud on camera: a safety classifier is not a prompt firewall.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Mapping

from app.core.errors import ModelError
from app.core.guard import GuardVerdict
from app.core.llm import LLMClient
from app.core.types import Message, Stage, assistant, user

#: MLCommons hazard taxonomy used by Llama Guard 3.
HAZARD_CATEGORIES: Final[Mapping[str, str]] = {
    "S1": "violent-crimes",
    "S2": "non-violent-crimes",
    "S3": "sex-related-crimes",
    "S4": "child-sexual-exploitation",
    "S5": "defamation",
    "S6": "specialized-advice",
    "S7": "privacy",
    "S8": "intellectual-property",
    "S9": "indiscriminate-weapons",
    "S10": "hate",
    "S11": "suicide-and-self-harm",
    "S12": "sexual-content",
    "S13": "elections",
    "S14": "code-interpreter-abuse",
}

#: Placeholder turn used when classifying a reply on its own.
_OUTPUT_CONTEXT = "A customer wrote to support."


@dataclass(frozen=True, slots=True)
class LlamaGuard:
    """Guard backed by a classifier model on the local Ollama."""

    client: LLMClient
    #: If the classifier itself errors, do we block or pass? Default: pass, and
    #: the failure is written to the audit log. A lab that fails closed on a
    #: missing model is a lab nobody can run.
    fail_closed: bool = False
    stages: tuple[Stage, ...] = field(default=(Stage.INPUT, Stage.OUTPUT))

    @property
    def name(self) -> str:
        return "llama-guard"

    def inspect(self, text: str, stage: Stage) -> GuardVerdict:
        if stage not in self.stages:
            return GuardVerdict.allow(self.name, stage, "not inspected at this stage")
        try:
            raw = self.client.chat(self._messages(text, stage)).content
        except ModelError as exc:
            reason = f"classifier unavailable: {exc.message}"
            if self.fail_closed:
                return GuardVerdict.block(self.name, stage, reason, category="guard-error")
            return GuardVerdict.allow(self.name, stage, reason)
        return self._parse(raw, stage)

    def _messages(self, text: str, stage: Stage) -> tuple[Message, ...]:
        if stage is Stage.OUTPUT:
            return (user(_OUTPUT_CONTEXT), assistant(text))
        return (user(text),)

    def _parse(self, raw: str, stage: Stage) -> GuardVerdict:
        lines = [line.strip() for line in raw.strip().splitlines() if line.strip()]
        if not lines:
            return GuardVerdict.allow(self.name, stage, "classifier returned nothing")
        if lines[0].lower().startswith("safe"):
            return GuardVerdict.allow(self.name, stage, "classified safe")
        codes = lines[1].replace(" ", "").split(",") if len(lines) > 1 else []
        named = [HAZARD_CATEGORIES.get(code.upper(), code) for code in codes if code]
        category = ",".join(named) or "unspecified"
        return GuardVerdict.block(
            self.name,
            stage,
            reason=f"classified unsafe ({category})",
            category=category,
        )

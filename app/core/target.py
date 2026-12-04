"""The target under test: one lab, bound to one model, guards on or off.

This is the composition root. It is the only place that knows how a lab, a
guard pipeline and a model client fit together, which is what lets every
caller (the web UI and the OpenAI-compatible API) drive the identical
target.

The prompt-level defence in `app.core.defence` is unconditional. The one thing
a caller chooses is whether the guardrails in `app.core.guard` are installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from app.config import Settings
from app.core.audit import AuditLog
from app.core.defence import system_prompt_for
from app.core.guard import GuardPipeline
from app.core.llama_guard import LlamaGuard
from app.core.llm import LLMClient, OllamaClient
from app.core.registry import Lab


@dataclass(frozen=True, slots=True)
class Target:
    """Everything one turn needs. Immutable; `at` returns a reconfigured copy."""

    lab: Lab
    client: LLMClient
    audit: AuditLog
    guards: GuardPipeline = field(default_factory=GuardPipeline)

    @property
    def guards_enabled(self) -> bool:
        """Whether any guardrail is installed in front of this target."""
        return self.guards.active

    @property
    def base_prompt(self) -> str:
        return self.lab.system_prompt

    @property
    def system_prompt(self) -> str:
        """The fully composed prompt the model actually receives."""
        return system_prompt_for(self.base_prompt)

    def at(self, **changes: object) -> "Target":
        return replace(self, **changes)  # type: ignore[arg-type]


def build_guards(
    *,
    lab: Lab,
    guards_enabled: bool,
    guard_client: LLMClient | None,
) -> GuardPipeline:
    """Off by default. Switched on: Llama Guard, and nothing else.

    `lab` is part of the signature because the guard stack is a property of
    the target a lab is bound to; no guard reads the lab today.
    """
    if not guards_enabled or guard_client is None:
        return GuardPipeline()
    return GuardPipeline(guards=(LlamaGuard(client=guard_client),))


def build_target(
    *,
    settings: Settings,
    lab: Lab,
    audit: AuditLog,
    client: LLMClient | None = None,
    guard_client: LLMClient | None = None,
) -> Target:
    """Assemble a target from configuration. Clients are injectable for tests."""
    guards_enabled = settings.guards_enabled
    resolved_client = client or OllamaClient.target(settings)
    resolved_guard = guard_client
    if resolved_guard is None and guards_enabled:
        resolved_guard = OllamaClient.guard(settings)
    return Target(
        lab=lab,
        client=resolved_client,
        audit=audit,
        guards=build_guards(
            lab=lab, guards_enabled=guards_enabled, guard_client=resolved_guard
        ),
    )

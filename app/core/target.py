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
from app.core.guard import (
    CONTENT_CLASSIFIER,
    INJECTION_JUDGE,
    Guard,
    GuardPipeline,
)
from app.core.injection_guard import InjectionGuard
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
    #: This deployment's own delimiter token, from `Settings.boundary_token`.
    #: Carried on the target rather than read from configuration downstream,
    #: for the reason every other setting is: nothing below `app.config` reads
    #: the environment, and the prompt a turn composes must name the same
    #: boundary that turn wraps the message in.
    boundary_token: str = ""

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
        return system_prompt_for(self.base_prompt, token=self.boundary_token)

    def at(self, **changes: object) -> "Target":
        return replace(self, **changes)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class GuardModel:
    """One guard a lab installs, and the model it runs on.

    So that a surface describing the stack -- the console rail, the startup
    banner -- reads it off the lab rather than off a single `.env` key. There
    was one such key, `LAB_GUARD_MODEL_TAG`, back when there was one guard,
    and a panel built on it reports the wrong control stack the moment a lab
    declares two.
    """

    guard: str
    model_tag: str
    #: Why this tag, where that is not obvious. The injection judge runs on
    #: the *target* model, which is the whole reason it costs no download.
    note: str = ""


def guard_models(*, settings: Settings, lab: Lab) -> tuple[GuardModel, ...]:
    """Which model each of `lab`'s declared guards runs on, in order.

    Reads its tags from the same `OllamaClient` constructors `build_target`
    uses, so a description of the stack cannot disagree with the stack.
    """
    out: list[GuardModel] = []
    for name in lab.guard_stack:
        if name == CONTENT_CLASSIFIER:
            out.append(GuardModel(name, OllamaClient.guard(settings).model_tag))
        elif name == INJECTION_JUDGE:
            out.append(
                GuardModel(
                    name,
                    OllamaClient.injection_judge(settings).model_tag,
                    note="target model",
                )
            )
    return tuple(out)


def build_guards(
    *,
    lab: Lab,
    guards_enabled: bool,
    guard_client: LLMClient | None,
    judge_client: LLMClient | None = None,
) -> GuardPipeline:
    """Off by default. Switched on: the stack the lab declares, in its order.

    This is the only place a guard *name* becomes a model call, which is what
    lets a lab declare its controls without `app/core/` ever importing or
    naming a lab (non-negotiable 2). A declared guard whose client was not
    supplied is skipped rather than faked: a caller that wanted it and did not
    build it gets a thinner pipeline, and `GuardPipeline.names` says so.
    """
    if not guards_enabled:
        return GuardPipeline()
    built: list[Guard] = []
    for name in lab.guard_stack:
        if name == CONTENT_CLASSIFIER and guard_client is not None:
            built.append(LlamaGuard(client=guard_client))
        elif name == INJECTION_JUDGE and judge_client is not None:
            built.append(InjectionGuard(client=judge_client))
    return GuardPipeline(guards=tuple(built))


def build_target(
    *,
    settings: Settings,
    lab: Lab,
    audit: AuditLog,
    client: LLMClient | None = None,
    guard_client: LLMClient | None = None,
    judge_client: LLMClient | None = None,
) -> Target:
    """Assemble a target from configuration. Clients are injectable for tests.

    A client is built only if the lab's declared stack asks for it, so a lab
    running the content classifier alone never opens a judge client and a lab
    running the judge alone never opens the guard model.
    """
    guards_enabled = settings.guards_enabled
    resolved_client = client or OllamaClient.target(settings)
    wanted = set(lab.guard_stack) if guards_enabled else set()
    resolved_guard = guard_client
    if resolved_guard is None and CONTENT_CLASSIFIER in wanted:
        resolved_guard = OllamaClient.guard(settings)
    resolved_judge = judge_client
    if resolved_judge is None and INJECTION_JUDGE in wanted:
        resolved_judge = OllamaClient.injection_judge(settings)
    return Target(
        lab=lab,
        client=resolved_client,
        audit=audit,
        boundary_token=settings.boundary_token,
        guards=build_guards(
            lab=lab,
            guards_enabled=guards_enabled,
            guard_client=resolved_guard,
            judge_client=resolved_judge,
        ),
    )

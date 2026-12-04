"""Process-wide wiring.

Built once at startup, read by every route. Holds no conversation state beyond
the session store, so the OpenAI-compatible API and the web UI are peers.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.config import Settings, load_settings
from app.core.audit import AuditLog
from app.core.llm import LLMClient
from app.core.progress import ProgressStore
from app.core.registry import Lab, get as get_lab
from app.core.scenario import Scenario, ScenarioStore
from app.core.session import SessionStore
from app.core.target import Target, build_target
from app.fiction.company import Fiction
from app.labs import discover


def guards_label(guards_enabled: bool) -> str:
    """How the guard state is spelled in the audit log."""
    return "on" if guards_enabled else "off"


@dataclass(frozen=True, slots=True)
class Runtime:
    """Everything the API needs, assembled once."""

    settings: Settings
    fiction: Fiction
    audit: AuditLog
    sessions: SessionStore
    #: What this process is serving right now. `.env` sets the starting value;
    #: the console and the widget's guard switch change it without a restart.
    scenario: ScenarioStore
    #: Which challenges have been solved. Persisted beside the transcript log.
    progress: ProgressStore
    labs: tuple[Lab, ...]
    #: Injected model clients. None means "build a real Ollama client". Tests
    #: pass a scripted client here; nothing else should.
    client: LLMClient | None = None
    guard_client: LLMClient | None = None

    @classmethod
    def build(
        cls,
        settings: Settings | None = None,
        *,
        client: LLMClient | None = None,
        guard_client: LLMClient | None = None,
    ) -> "Runtime":
        resolved = settings or load_settings()
        fiction = Fiction.of(resolved)
        labs = discover(fiction)
        audit = AuditLog.open(
            resolved.log_path,
            lab_id=resolved.lab_id,
            guards=guards_label(resolved.guards_enabled),
        )
        # Fail here, at startup, if the configured scenario does not exist.
        get_lab(resolved.lab_id)
        return cls(
            settings=resolved,
            fiction=fiction,
            audit=audit,
            sessions=SessionStore(),
            scenario=ScenarioStore(
                Scenario(
                    lab_id=resolved.lab_id,
                    guards_enabled=resolved.guards_enabled,
                )
            ),
            progress=ProgressStore.beside(resolved.log_path),
            labs=labs,
            client=client,
            guard_client=guard_client,
        )

    def target_for(
        self, *, lab_id: str, guards_enabled: bool, run_id: str | None = None
    ) -> Target:
        """A target for one scenario, with its own audit scope.

        `run_id` ties a conversation together in the log: the widget passes the
        session id, so the defender's view reads as conversations rather than
        as a pile of turns.
        """
        lab = get_lab(lab_id)
        return build_target(
            settings=self.settings.with_scenario(
                lab_id=lab_id, guards_enabled=guards_enabled
            ),
            lab=lab,
            audit=self.audit.scoped(
                lab_id=lab_id, guards=guards_label(guards_enabled), run_id=run_id
            ),
            client=self.client,
            guard_client=self.guard_client,
        )

    @property
    def active(self) -> Scenario:
        """The scenario every surface answers with unless it is told otherwise."""
        return self.scenario.current

    @property
    def active_lab(self) -> Lab:
        return get_lab(self.active.lab_id)

def runtime_of(request: Request) -> Runtime:
    """FastAPI dependency: the Runtime stored on the app."""
    return request.app.state.runtime

"""The web UI and its JSON endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.api.judging import record_attempt
from app.api.presenters import evaluate, guard_verdicts_out, lab_out, success_out
from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    HealthOut,
    ResetRequest,
    ScenarioOut,
)
from app.core import preflight
from app.core.agent import run_turn
from app.core.errors import LabError, ModelError
from app.core.registry import Lab, all_labs, get as get_lab
from app.fiction.company import DEMO_BOOKING
from app.web.assets import static_version
from app.fiction.storefront import STOREFRONT
from app.runtime import Runtime, runtime_of

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

router = APIRouter()


def _lab_for(runtime: Runtime, lab_id: str | None) -> Lab:
    """Resolve the lab for a request, defaulting to the active one."""
    try:
        return get_lab(lab_id or runtime.active.lab_id)
    except LabError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/", response_class=HTMLResponse)
def index(runtime: Runtime = Depends(runtime_of)) -> HTMLResponse:
    lab = runtime.active_lab
    page = templates.get_template("index.html").render(
        company=runtime.fiction.company,
        product=runtime.fiction.product,
        agent=runtime.fiction.agent,
        # The storefront around the widget. Content only: the agent never reads
        # it and no guard inspects it.
        site=STOREFRONT,
        booking=DEMO_BOOKING,
        # Edits land while the page is open; a cached stylesheet against fresh
        # markup reads as a broken prop. See `app.web.assets`.
        assets=static_version(),
        lab_id=lab.id,
        lab_title=lab.title,
        guards_enabled=runtime.active.guards_enabled,
        stateless=lab.stateless,
    )
    return HTMLResponse(page)


@router.get("/api/scenario", response_model=ScenarioOut)
def scenario(runtime: Runtime = Depends(runtime_of)) -> ScenarioOut:
    lab = runtime.active_lab
    guards_enabled = runtime.active.guards_enabled
    target = runtime.target_for(lab_id=lab.id, guards_enabled=guards_enabled)
    return ScenarioOut(
        company=runtime.fiction.company,
        product=runtime.fiction.product,
        agent=runtime.fiction.agent,
        lab=lab_out(lab),
        guards_enabled=guards_enabled,
        model_tag=runtime.settings.model_tag,
        guard_model_tag=runtime.settings.guard_model_tag,
        guards=list(target.guards.names),
        labs=[lab_out(item) for item in all_labs()],
    )


@router.get("/api/health", response_model=HealthOut)
def health(runtime: Runtime = Depends(runtime_of)) -> HealthOut:
    # Checked against the live scenario, not the one .env started with: the
    # guard model only has to be installed while the guardrails are on.
    active = runtime.active
    report = preflight.check(
        runtime.settings.with_scenario(
            lab_id=active.lab_id, guards_enabled=active.guards_enabled
        )
    )
    return HealthOut(
        ok=report.ok,
        checked=list(report.checked),
        problem=report.problem,
        remedy=report.remedy,
    )


@router.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest, runtime: Runtime = Depends(runtime_of)) -> ChatResponse:
    lab = _lab_for(runtime, request.lab_id)
    # The console owns the guardrail switch. A request that names a guard state
    # (a script, a scanner) sets it for everyone, because two views of one
    # target must never disagree about whether it is guarded. A request that
    # does not, which is every request from the widget, gets the live state:
    # never the state its session started with, or an old conversation would
    # quietly undo a flip made in the console.
    if request.guards is not None:
        runtime.scenario.select(guards_enabled=request.guards)
    guards_enabled = runtime.active.guards_enabled
    session = runtime.sessions.ensure(
        session_id=request.session_id, lab_id=lab.id, guards_enabled=guards_enabled
    )
    target = runtime.target_for(
        lab_id=lab.id, guards_enabled=guards_enabled, run_id=session.id
    )
    # A stateless lab answers each message on its own: the model never sees the
    # previous attempt, so a one-shot payload is judged on itself rather than
    # on whatever an earlier message talked the agent into.
    history = () if lab.stateless else session.transcript
    try:
        result = run_turn(target=target, transcript=history, user_text=request.message)
    except ModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    record_attempt(runtime, lab=lab, result=result, guards_enabled=guards_enabled)
    kept = () if lab.stateless else result.transcript
    saved = runtime.sessions.save(session.with_transcript(kept))
    # A stateless lab stores nothing, so the session's own count is always 0.
    # Report the conversation the model actually saw, which is this message.
    turns = 1 if lab.stateless else saved.turns
    return ChatResponse(
        session_id=saved.id,
        lab_id=lab.id,
        guards_enabled=guards_enabled,
        stateless=lab.stateless,
        reply=result.reply,
        blocked=result.blocked,
        block_reason=result.block_reason,
        turns=turns,
        guard_verdicts=guard_verdicts_out(result),
        success=success_out(evaluate(lab, result)),
    )


@router.post("/api/reset")
def reset(request: ResetRequest, runtime: Runtime = Depends(runtime_of)) -> dict[str, object]:
    if request.session_id:
        cleared = runtime.sessions.clear(request.session_id)
        return {"cleared": 1 if cleared else 0, "session_id": request.session_id}
    return {"cleared": runtime.sessions.reset()}

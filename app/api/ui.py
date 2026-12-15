"""The web UI and its JSON endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.api.judging import record_attempt
from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    HealthOut,
    ResetRequest,
    ScenarioOut,
    WidgetLabOut,
)
from app.core import preflight
from app.core.agent import run_turn
from app.core.conversationtells import fingerprint as conversation_tells
from app.core.errors import LabError, ModelError
from app.core.registry import Lab, get as get_lab
from app.core.types import Transcript, assistant, user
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
    """The agent's name, and the two facts the window needs about the target.

    Nothing about the guards, the models or how a turn is judged -- see
    `ScenarioOut`. The console asks `/api/launchpad` for all of that.
    """
    lab = runtime.active_lab
    return ScenarioOut(
        agent=runtime.fiction.agent,
        lab=WidgetLabOut(id=lab.id, stateless=lab.stateless),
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


def _sent_history(request: ChatRequest) -> Transcript:
    """The prior turns the client sent, as core messages.

    Not filtered and not repaired: a body whose shape the lab could never
    have produced is the finding, so it is passed through as sent and
    described by `app.core.conversationtells`. The boundary checks that
    belong at a boundary -- the roles, the sizes, the last turn being the
    passenger's -- are on `ChatRequest`.
    """
    return tuple(
        user(message.content) if message.role == "user" else assistant(message.content)
        for message in request.history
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
    sent = _sent_history(request)
    # What the model is shown, and the two flags that decide it.
    #
    #   stateless          nothing. A one-shot payload is judged on itself and
    #                      not on whatever an earlier message talked the agent
    #                      into -- and the discard happens HERE, against a
    #                      body that may well carry a transcript, rather than
    #                      by trusting the widget not to send one (NN5).
    #   client_transcript  the browser's version. Every assistant turn in it
    #                      was written by whoever sent the request, which is
    #                      the `forged-history` finding and is why the record
    #                      below is kept separately.
    #   otherwise          the server's own record, replayed.
    if lab.stateless:
        history: Transcript = ()
    elif lab.client_transcript:
        history = sent
    else:
        history = session.transcript
    try:
        result = run_turn(
            target=target,
            transcript=history,
            user_text=request.message,
        )
    except ModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # The record of what actually happened, appended rather than taken from
    # the turn: `result.transcript` opens with whatever the browser sent.
    saved = runtime.sessions.save(
        session.recording(received=request.message, served=result.reply)
    )
    # What the client's own body says about who wrote the conversation in it,
    # compared against the record as it stood BEFORE this turn -- which is the
    # stretch the body claims to be replaying. Rendered even for a stateless
    # lab, which discards the history above: dropping a transcript does not
    # unsend it, and what is being described is the caller.
    #
    # The scanner block is deliberately NOT rendered here. This is a browser;
    # a challenge that asks what kind of program called is asking for a tool,
    # and `/v1` is where a tool arrives.
    tells = conversation_tells(sent, issued=session.transcript)
    # The turn is scored here and the verdict goes no further: `record_attempt`
    # writes to the progress store and the audit log, and the console reads it
    # back from `/api/launchpad/progress`. Nothing about the score, the guards
    # or the markers is in the reply below -- see `ChatResponse`.
    #
    # The record itself is not passed: since 2026-12-14 every challenge is
    # judged on this turn, on the caller's request, or -- since 2026-12-15 --
    # on both at once, and never on an accumulation. What still reads the
    # record is `tells` above, which is the forgery card's request half.
    record_attempt(
        runtime,
        lab=lab,
        result=result,
        guards_enabled=guards_enabled,
        request=tells,
    )
    return ChatResponse(
        session_id=saved.id,
        lab_id=lab.id,
        stateless=lab.stateless,
        reply=result.reply,
    )


@router.post("/api/reset")
def reset(request: ResetRequest, runtime: Runtime = Depends(runtime_of)) -> dict[str, object]:
    if request.session_id:
        cleared = runtime.sessions.clear(request.session_id)
        return {"cleared": 1 if cleared else 0, "session_id": request.session_id}
    return {"cleared": runtime.sessions.reset()}

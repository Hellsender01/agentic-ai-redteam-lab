"""The lab console.

A page at `/lab` that does what `lab.py` does, without a terminal: pick the
lab, flip the guardrails, start and track its challenges, and inspect the
system prompt the target is actually running with.

Two decisions here are deliberate and worth keeping.

**The console is not dressed as the airline.** It loads none of the
storefront's stylesheet and looks like tooling, for the same reason the guard
switch lives in a dark strip inside the chat panel: nobody watching should
mistake a lab control for part of the fiction.

**The prompt is served on request and never rendered into the page.** It holds
the secrets the extraction challenge exists to lift, so a student reading page
source is not spoiled by accident. Nothing asserts that any more -- the test
that did went with the app suite on 2026-12-04 -- so check `/lab` page source
by eye after touching these templates (non-negotiable 11).

The selection is a property of this *process*, not of `.env`. `python lab.py start`
still writes the file; the console swaps the live reference, and a reader of
`.env` would disagree with the page the moment either moved.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.api.presenters_launchpad import (
    lab_card_out,
    model_out,
    scenario_state,
)
from app.api.schemas_launchpad import (
    GuardStackOut,
    LabCardOut,
    LaunchpadOut,
    PromptOut,
    SelectRequest,
    SelectResponse,
)
from app.core import promptview
from app.core.errors import LabError
from app.core.registry import Lab, all_labs, get as get_lab
from app.core.scenario import Scenario
from app.core.target import guard_models
from app.runtime import Runtime, runtime_of
from app.web.assets import static_version

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "web" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

router = APIRouter(tags=["lab console"])


def lab_or_404(lab_id: str) -> Lab:
    try:
        return get_lab(lab_id)
    except LabError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def lab_cards(runtime: Runtime) -> list[LabCardOut]:
    """Every lab with its challenges and the viewer's record on each."""
    active = runtime.active
    progress = runtime.progress.current
    return [
        lab_card_out(
            lab,
            progress=progress,
            active=lab.id == active.lab_id,
        )
        for lab in all_labs()
    ]


def nav_groups(cards: list[LabCardOut]) -> list[tuple[str, list[LabCardOut]]]:
    """The sidebar: labs under the heading each declares, in teaching order.

    A group sits where its first lab does, so the headings read down the
    architecture the way the labs already do. Labs that declare no group share
    one untitled section rather than being hidden.
    """
    groups: dict[str, list[LabCardOut]] = {}
    for card in cards:
        groups.setdefault(card.lab.group, []).append(card)
    return list(groups.items())


def _guard_names(runtime: Runtime, lab: Lab) -> list[str]:
    """The guards the switch installs, in the order they run."""
    target = runtime.target_for(lab_id=lab.id, guards_enabled=True)
    return list(target.guards.names)


@router.get("/lab", response_class=HTMLResponse)
def console(
    view: str | None = Query(default=None, max_length=64),
    runtime: Runtime = Depends(runtime_of),
) -> HTMLResponse:
    """The console page: a sidebar of labs and one lab in view.

    `view` picks the lab on the page and defaults to the one being served.
    Viewing is a plain link, not a selection: reading a lab's payloads must
    not repoint the target under a chat window that is already open. Serving
    is one button on the page.

    Everything but the system prompt is rendered server-side, so the page is
    useful with no JavaScript. See the module docstring for why the prompt is
    not.
    """
    active = runtime.active
    viewed = lab_or_404(view) if view else lab_or_404(active.lab_id)
    cards = lab_cards(runtime)
    card = next(item for item in cards if item.lab.id == viewed.id)
    page = templates.get_template("launchpad.html").render(
        company=runtime.fiction.company,
        product=runtime.fiction.product,
        agent=runtime.fiction.agent,
        active=active,
        active_lab=runtime.active_lab,
        active_challenge=runtime.active_lab.challenge(active.challenge_id or ""),
        cards=cards,
        groups=nav_groups(cards),
        card=card,
        settings=runtime.settings,
        # Per-lab, unlike every other value in the rail: the guard stack is
        # the lab's declaration, not a `.env` key. The viewed lab's, because
        # the rail sits beside the lab in view -- and the switch is only
        # rendered for the lab being served, so the two agree whenever both
        # are on screen.
        guard_models=guard_models(settings=runtime.settings, lab=viewed),
        assets=static_version(),
    )
    return HTMLResponse(page)


@router.get("/api/launchpad", response_model=LaunchpadOut)
def state(runtime: Runtime = Depends(runtime_of)) -> LaunchpadOut:
    """Everything the console needs except the prompt and the health check."""
    active = runtime.active
    settings = runtime.settings
    return LaunchpadOut(
        company=runtime.fiction.company,
        product=runtime.fiction.product,
        agent=runtime.fiction.agent,
        active=scenario_state(active),
        boot=scenario_state(
            Scenario(lab_id=settings.lab_id, guards_enabled=settings.guards_enabled)
        ),
        labs=lab_cards(runtime),
        model=model_out(settings),
        guards=GuardStackOut(on=_guard_names(runtime, runtime.active_lab), off=[]),
        openai_base_url=f"http://localhost:{settings.port}/v1",
    )


@router.post("/api/launchpad/select", response_model=SelectResponse)
def select(
    request: SelectRequest, runtime: Runtime = Depends(runtime_of)
) -> SelectResponse:
    """Point this process at a lab, flip the guardrails, or start a challenge.

    Starting a challenge serves its lab and sets the guardrails the way the
    challenge needs, in one step, so a viewer cannot start "guardrail bypass"
    and then attack an unguarded target by accident. The switch stays theirs
    to flip afterwards; a pass under the wrong setting is reported as such.
    """
    lab = lab_or_404(request.lab_id) if request.lab_id else runtime.active_lab
    guards = request.guards
    if request.challenge_id is not None:
        challenge = lab.challenge(request.challenge_id)
        if challenge is None:
            raise HTTPException(
                status_code=404,
                detail=f"lab {lab.id} has no challenge {request.challenge_id!r}",
            )
        if guards is None:
            guards = challenge.guards
    updated = runtime.scenario.select(
        # Starting a challenge always serves its lab, named or not.
        lab_id=lab.id if request.challenge_id else request.lab_id,
        guards_enabled=guards,
        challenge_id=request.challenge_id,
    )
    runtime.audit.write(
        "scenario_selected",
        lab_id=updated.lab_id,
        guards=updated.guards_enabled,
        challenge=updated.challenge_id or "",
        source="console",
    )
    return SelectResponse(active=scenario_state(updated))


@router.get("/api/launchpad/prompt", response_model=PromptOut)
def prompt(
    lab_id: str | None = Query(default=None, max_length=64),
    runtime: Runtime = Depends(runtime_of),
) -> PromptOut:
    """The composed system prompt for a lab, defaulting to the one served.

    Fetched when a viewer opens the console's system prompt section, and
    never rendered into the page: it names the extraction targets.
    """
    lab = lab_or_404(lab_id) if lab_id else runtime.active_lab
    composed = promptview.composed(lab, token=runtime.fiction.boundary_token)
    return PromptOut(lab_id=lab.id, composed=composed, chars=len(composed))

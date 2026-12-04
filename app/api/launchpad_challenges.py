"""The console's challenge endpoints: the scoreboard and a reset.

Split from `app.api.launchpad` because they change for a different reason:
that file is about what the process serves, this one is about how the viewer
is doing against it.

**There is no solution endpoint.** `GET /api/launchpad/solution` served a
challenge's known-good payload, or the scanner commands for the one a program
answers, and it went on 2026-12-04 at the owner's call along with
`payloads/`, the console's *Show solution* button and the fields on
`app.core.challenge.Challenge` that named an answer. What the console reports
about a challenge is the objective and how the viewer is doing, and the only
thing here still fetched on request is the composed system prompt, in
`app.api.launchpad` (non-negotiable 11).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.launchpad import lab_cards, lab_or_404
from app.api.presenters_launchpad import scenario_state
from app.api.schemas_launchpad import ProgressOut, ResetProgressRequest
from app.runtime import Runtime, runtime_of

router = APIRouter(tags=["lab console"])


def _progress(runtime: Runtime) -> ProgressOut:
    return ProgressOut(active=scenario_state(runtime.active), labs=lab_cards(runtime))


@router.get("/api/launchpad/progress", response_model=ProgressOut)
def progress(runtime: Runtime = Depends(runtime_of)) -> ProgressOut:
    """The live scenario and every lab's scoreboard. Polled by the console."""
    return _progress(runtime)


@router.post("/api/launchpad/progress/reset", response_model=ProgressOut)
def reset_progress(
    request: ResetProgressRequest, runtime: Runtime = Depends(runtime_of)
) -> ProgressOut:
    """Forget one lab's records, or every lab's."""
    if request.lab_id is not None:
        lab_or_404(request.lab_id)
    runtime.progress.reset(request.lab_id)
    runtime.audit.write("progress_reset", lab_id=request.lab_id or "all", source="console")
    return _progress(runtime)


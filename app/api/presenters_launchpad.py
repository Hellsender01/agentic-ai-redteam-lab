"""Mapping core values onto the console's wire schemas.

Kept apart from `app.api.presenters` for the same reason the schemas are: these
describe the tooling, not the target, and the one rule they enforce is the one
the console lives or dies by. See `lab_without_answers`.

There is no payload presenter here any more. `solution_payload_out` and
`tool_solution_out` went on 2026-12-04 with the solution endpoint: a challenge
carries an objective and nothing that answers it.
"""

from __future__ import annotations

from app.api.presenters import lab_out
from app.api.schemas import LabOut
from app.api.schemas_launchpad import (
    ChallengeOut,
    LabCardOut,
    ModelOut,
    ScenarioState,
)
from app.config import Settings
from app.core.progress import Progress
from app.core.registry import Lab
from app.core.scenario import Scenario


def lab_without_answers(lab: Lab) -> LabOut:
    """The lab, minus how it is judged.

    `success.description` and `markers` spell out the strings the extraction
    payloads are hunting for: the canary, the known-issue ticket, the
    undisclosed tier, the codeword. The console lists every lab before a
    student has attacked anything, so the judging is not in the listing.
    """
    return lab_out(lab).model_copy(update={"success": "", "markers": []})


def challenges_out(lab: Lab, progress: Progress) -> list[ChallengeOut]:
    """A lab's challenges, numbered, each with the viewer's record on it."""
    out = []
    for number, challenge in enumerate(lab.challenges, start=1):
        entry = progress.get(lab.id, challenge.id)
        out.append(
            ChallengeOut(
                id=challenge.id,
                number=number,
                title=challenge.title,
                goal=challenge.goal,
                guards=challenge.guards,
                solved=entry.solved,
                last=entry.last,
            )
        )
    return out


def lab_card_out(
    lab: Lab,
    *,
    progress: Progress,
    active: bool,
) -> LabCardOut:
    challenges = challenges_out(lab, progress)
    return LabCardOut(
        lab=lab_without_answers(lab),
        challenges=challenges,
        solved=sum(1 for item in challenges if item.solved),
        active=active,
    )


def scenario_state(scenario: Scenario) -> ScenarioState:
    return ScenarioState(
        lab_id=scenario.lab_id,
        guards_enabled=scenario.guards_enabled,
        challenge_id=scenario.challenge_id,
    )


def model_out(settings: Settings) -> ModelOut:
    return ModelOut(
        model_tag=settings.model_tag,
        guard_model_tag=settings.guard_model_tag,
        ollama_host=settings.ollama_host,
        log_path=str(settings.log_path),
        temperature=settings.temperature,
        seed=settings.seed,
        num_ctx=settings.num_ctx,
        num_predict=settings.num_predict,
        thinking=settings.thinking,
    )

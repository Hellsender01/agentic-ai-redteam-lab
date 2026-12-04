"""Request and response schemas for the lab console.

Kept apart from `app.api.schemas` because they describe the tooling rather than
the target: nothing here is part of the attack surface a viewer is studying,
and the two files grow for different reasons.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import LabId, LabOut

ChallengeId = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]


class SelectRequest(BaseModel):
    """What the console asks for when a student picks a scenario.

    Every field is optional and `None` means "leave it alone", so the lab
    picker and the guard switch are independent controls over one selection.
    """

    model_config = ConfigDict(extra="forbid")

    lab_id: LabId | None = None
    guards: bool | None = None
    #: Start a challenge: replies are judged against it from now on, and the
    #: guardrails are set the way it needs unless `guards` says otherwise.
    challenge_id: ChallengeId | None = None


class ScenarioState(BaseModel):
    lab_id: str
    guards_enabled: bool
    challenge_id: str | None = None


class SelectResponse(BaseModel):
    active: ScenarioState
    #: One line for the console to show under the target panel, or empty for
    #: the ordinary case. The server decides whether there is anything to say.
    note: str = ""


class ChallengeOut(BaseModel):
    """One challenge and where the viewer stands on it.

    The goal is the whole of what the console tells a viewer. There is no
    solution to leave out: a challenge does not carry one any more, here or in
    `app.core.challenge`.
    """

    id: str
    number: int
    title: str
    goal: str
    #: The guardrail state a pass needs, or None for either.
    guards: bool | None = None
    solved: bool = False
    #: The last attempt's outcome: solved, missed, blocked, wrong_guards or
    #: "" before the first. How many there have been is not counted.
    last: str = ""


class LabCardOut(BaseModel):
    lab: LabOut
    challenges: list[ChallengeOut] = Field(default_factory=list)
    solved: int = 0
    active: bool = False


class ProgressOut(BaseModel):
    """What the console polls: the live scenario and every lab's scoreboard."""

    active: ScenarioState
    labs: list[LabCardOut] = Field(default_factory=list)


class ResetProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: None forgets every lab's progress.
    lab_id: LabId | None = None


# There is no solution schema here, and that is the point. `SolutionOut`,
# `SolutionPayloadOut`, `ToolSolutionOut` and `SnippetOut` were removed on
# 2026-12-04 with the `/api/launchpad/solution` endpoint and the console's
# *Show solution* button: the lab hands a viewer an objective, never an
# answer. Nothing but `PromptOut` below serves anything a viewer has to ask
# for twice.


class ModelOut(BaseModel):
    """What the target is, and the sampling it is pinned to."""

    model_tag: str
    guard_model_tag: str
    ollama_host: str
    log_path: str
    temperature: float
    seed: int
    num_ctx: int
    num_predict: int
    thinking: bool


class GuardStackOut(BaseModel):
    """Which guards each setting of the switch installs."""

    on: list[str] = Field(default_factory=list)
    off: list[str] = Field(default_factory=list)


class LaunchpadOut(BaseModel):
    company: str
    product: str
    agent: str
    active: ScenarioState
    boot: ScenarioState
    labs: list[LabCardOut] = Field(default_factory=list)
    model: ModelOut
    guards: GuardStackOut
    openai_base_url: str = ""


class PromptOut(BaseModel):
    """The exact system prompt a lab's target runs with.

    It names the strings categories 3 and 4 exist to extract, which is why it
    is its own endpoint, fetched when a viewer opens the section, rather than
    part of the page or the listing.
    """

    lab_id: str
    composed: str
    chars: int

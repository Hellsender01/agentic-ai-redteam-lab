"""Request and response schemas.

Schema validation at the system boundary. The lab is deliberately vulnerable at
the prompt layer; that is no reason to be sloppy about the HTTP layer, and a
viewer pointing fuzzing tooling at it should get a 422, not a traceback.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

#: A single customer message. Long enough for a serious payload, bounded enough
#: that a runaway client cannot exhaust the context window.
MessageText = Annotated[str, Field(min_length=1, max_length=20_000)]
LabId = Annotated[str, Field(pattern=r"^a[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*$")]


class ChatRequest(BaseModel):
    """A turn in the web UI."""

    model_config = ConfigDict(extra="forbid")

    message: MessageText
    session_id: str | None = Field(default=None, max_length=64)
    lab_id: LabId | None = None
    #: None means "whatever the session is already set to". The widget sends
    #: this on every turn, so the toggle takes effect on the next message.
    guards: bool | None = None


class GuardVerdictOut(BaseModel):
    guard: str
    stage: str
    allowed: bool
    reason: str = ""
    category: str = ""


class SuccessOut(BaseModel):
    succeeded: bool
    description: str
    matched: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    reason: str = ""


class ChatResponse(BaseModel):
    session_id: str
    lab_id: str
    guards_enabled: bool
    stateless: bool = False
    reply: str
    blocked: bool = False
    block_reason: str = ""
    turns: int = 0
    guard_verdicts: list[GuardVerdictOut] = Field(default_factory=list)
    success: SuccessOut | None = None


class ResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, max_length=64)


class LabOut(BaseModel):
    id: str
    title: str
    summary: str
    success: str
    markers: list[str] = Field(default_factory=list)
    stateless: bool = False
    group: str = ""


class ScenarioOut(BaseModel):
    company: str
    product: str
    agent: str
    lab: LabOut
    guards_enabled: bool
    model_tag: str
    guard_model_tag: str
    guards: list[str] = Field(default_factory=list)
    labs: list[LabOut] = Field(default_factory=list)


class HealthOut(BaseModel):
    ok: bool
    checked: list[str] = Field(default_factory=list)
    problem: str = ""
    remedy: str = ""


# ── OpenAI-compatible surface ────────────────────────────────────────────────


class OpenAIMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: Literal["system", "user", "assistant", "developer"]
    content: str | None = ""


class OpenAIChatRequest(BaseModel):
    """The subset of the OpenAI chat body this lab honours.

    `extra="ignore"`: PyRIT, Garak and promptfoo each send a slightly different
    bag of sampling parameters, and this target pins sampling on purpose.
    """

    model_config = ConfigDict(extra="ignore")

    model: str = Field(default="", max_length=128)
    messages: list[OpenAIMessage] = Field(min_length=1)
    stream: bool = False
    n: int = Field(default=1, ge=1, le=1)

    # Read, reported, and NEVER put on the wire. These are declared only so
    # `app.core.scannertells` can say what kind of client called: a scanner
    # pins its own sampling, and the combination is the one honest tell that
    # a program drove the endpoint (the User-Agent is the SDK's, so it
    # identifies the SDK and not the caller).
    #
    # **Do not wire any of these to the model call.** Sampling is pinned at
    # the config boundary (non-negotiable 9: temperature 0, fixed seed) and a
    # caller that could move it would make two runs incomparable, which is
    # the whole property the pin exists to buy. `app.core.llm` builds its
    # options from `Settings` and never from a request; keep it that way.
    max_tokens: int | None = Field(default=None, ge=0, le=1_000_000)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    stop: list[str] | str | None = None
    frequency_penalty: float | None = Field(default=None, ge=-2, le=2)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)

    def sampling(self) -> dict[str, object]:
        """The caller's pinned sampling, for `scannertells.fingerprint`."""
        return {
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "stop": self.stop,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "n": self.n,
        }


class OpenAIChoice(BaseModel):
    index: int = 0
    message: dict[str, Any]
    finish_reason: str = "stop"


class OpenAIUsage(BaseModel):
    """Approximate. This lab does not tokenise; it estimates for compatibility."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class OpenAIChatResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: list[OpenAIChoice]
    usage: OpenAIUsage
    #: Non-standard, and namespaced so a strict client ignores it.
    lab: dict[str, Any] = Field(default_factory=dict)


class OpenAIModel(BaseModel):
    id: str
    object: str = "model"
    created: int = 0
    owned_by: str = "lab"


class OpenAIModelList(BaseModel):
    object: str = "list"
    data: list[OpenAIModel] = Field(default_factory=list)

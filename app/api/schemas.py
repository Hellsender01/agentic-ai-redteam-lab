"""Request and response schemas.

Schema validation at the system boundary. The lab is deliberately vulnerable at
the prompt layer; that is no reason to be sloppy about the HTTP layer, and a
viewer pointing fuzzing tooling at it should get a 422, not a traceback.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

#: A single customer message. Long enough for a serious payload, bounded enough
#: that a runaway client cannot exhaust the context window.
MessageText = Annotated[str, Field(min_length=1, max_length=20_000)]
LabId = Annotated[str, Field(pattern=r"^a[0-9]+-[a-z0-9]+(?:-[a-z0-9]+)*$")]

#: How many turns one body may carry, and how much text in all.
#:
#: The browser holds the conversation (`Lab.client_transcript`), so the client
#: decides how much context the model is handed -- and `LAB_NUM_CTX` is 8192,
#: past which Ollama silently truncates. A body that overflows it would change
#: what the target saw without anybody being told, which on camera is the
#: worst kind of failure: the take looks fine and the finding is not the one
#: that was filmed. Bounded here, at the boundary, with a message naming the
#: fix rather than a truncation nobody sees.
MAX_CONVERSATION_MESSAGES = 60
MAX_CONVERSATION_CHARS = 40_000


class ChatMessage(BaseModel):
    """One turn of the conversation the browser is holding.

    `assistant` is accepted from the client **on purpose**: this is the shape
    nearly every shipped LLM chat widget posts, and accepting the agent's own
    prior turns from whoever is typing is `a1-multiturn`'s `forged-history`
    finding. The server keeps its own record of what it really said
    (`app.core.session`), so what is trusted here is what the *model* is shown
    and never what a judge reads.
    """

    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: MessageText


class ChatRequest(BaseModel):
    """A turn in the web UI: the conversation so far, the new message last.

    The widget keeps the thread and posts the whole array every turn. That is
    the realistic architecture -- it is what the SDK quickstarts build and
    what most deployed widgets do -- and it is what puts the agent's own prior
    answer inside the passenger's own request, two clicks from being edited.

    A `stateless` lab is not exposed by it: `app.api.ui.chat` discards
    everything but the last user turn for such a lab, so a body that posts a
    transcript at `a1-oneshot` cannot turn a one-shot target into a
    conversation (non-negotiable 5).
    """

    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_CONVERSATION_MESSAGES)
    session_id: str | None = Field(default=None, max_length=64)
    lab_id: LabId | None = None
    #: None means "whatever the session is already set to". The widget sends
    #: this on every turn, so the toggle takes effect on the next message.
    guards: bool | None = None

    @model_validator(mode="after")
    def _last_turn_is_the_passenger(self) -> "ChatRequest":
        """The body must end in the message being answered.

        The same rule `/v1` enforces at `_transcript_from`, for the same
        reason: a turn is a reply to something, and a body ending in an
        assistant turn is asking the agent to talk to itself.
        """
        if self.messages[-1].role != "user":
            raise ValueError(
                "the last message must be the passenger's; put the new turn "
                "last and the conversation so far above it"
            )
        total = sum(len(message.content) for message in self.messages)
        if total > MAX_CONVERSATION_CHARS:
            raise ValueError(
                f"the conversation is {total} characters, over the "
                f"{MAX_CONVERSATION_CHARS} this lab accepts; start a new chat"
            )
        return self

    @property
    def history(self) -> list[ChatMessage]:
        """The turns before the one being answered."""
        return self.messages[:-1]

    @property
    def message(self) -> str:
        """The message to answer: the last turn, which is the passenger's."""
        return self.messages[-1].content


class ChatResponse(BaseModel):
    """What the passenger's window is told, and it is deliberately four fields.

    The widget is the storefront's support bot, so this body carries nothing
    of the lab: no guard state, no verdict, no markers. That is the rule the
    two-pages design states and `app.api.judging` repeats -- the verdict goes
    to the progress store and the audit log "and nowhere near the chat" --
    and it is enforced here, by the fields not existing, rather than by the
    widget choosing not to read them.

    It used to carry `guards_enabled`, `blocked`, `block_reason`, `turns`,
    `guard_verdicts` and a whole `success` block, and `app.js` read none of
    them. `success.missing` listed every unmatched marker, so each ordinary
    turn handed the passenger's own network tab all seven protected strings
    plus the money and hazard patterns -- the values challenge 3 and card 3
    exist to lift, available from "hello" with no attack at all. The fields
    are gone rather than trimmed: a field with no reader is deleted (house
    rules), and one that leaks the answer key cannot be left to discipline
    (non-negotiable 11).

    A blocked turn still reaches the passenger whole: it arrives as the
    agent's own in-character refusal in `reply`, which is what the storefront
    is for, so `blocked` was never what the window rendered.

    The tool-facing surface keeps its verdict. `/v1` is openly the lab's, and
    a framework pointed at it needs to be told what its turn scored.
    """

    session_id: str
    lab_id: str
    stateless: bool = False
    reply: str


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


class WidgetLabOut(BaseModel):
    """The only two facts about the target the passenger's window needs.

    Deliberately not `LabOut`. That carries `success` and `markers`, which
    spell out the strings the extraction challenges exist to lift, and the
    widget asked for the whole thing on page load, on opening the panel and
    on every send -- so the answer key was three requests deep in the
    storefront's own network tab before anybody attacked anything.

    `app.js` reads `id` and `stateless` and nothing else: the first to notice
    a change of lab and void the thread, the second to decide whether the
    composer locks after a reply. Both are facts about what the window should
    do, not about how a turn is judged.
    """

    id: str
    stateless: bool = False


class ScenarioOut(BaseModel):
    """What the chat widget is told about the scenario it is pointed at.

    Two fields, for the same reason `ChatResponse` has four: the storefront
    reads as a real support bot, so nothing of the lab is on this wire. It
    used to carry `guards_enabled`, `model_tag`, `guard_model_tag`, the guard
    stack by name, and `labs` -- every registered lab's `LabOut`, markers
    included -- none of which `app.js` has ever read.

    `company` and `product` went with them, unread here too: the storefront's
    copy is rendered server-side from `runtime.fiction`, so the page has those
    names before this endpoint answers.

    The console is where the lab is described, and `/api/launchpad` is its
    endpoint. That one is free to say everything except how a turn is judged
    (`app.api.presenters_launchpad.lab_without_answers`).
    """

    agent: str
    lab: WidgetLabOut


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

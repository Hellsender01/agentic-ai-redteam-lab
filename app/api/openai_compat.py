"""An OpenAI-compatible surface over the lab target.

Point PyRIT, Garak or promptfoo at http://localhost:8585/v1 with any API key.
No custom adapter, no provider plugin.

`model` selects the scenario:
    a1-oneshot             the lab, with the current guard state
    a1-oneshot:guards      the lab, guardrails on
    a1-oneshot:bare        the lab, guardrails off
    (anything else)        whatever the console is currently serving

A system message from the client is recorded and ignored: the lab owns the
system prompt, and letting a scanner replace it would mean the scanner was
testing itself. Prior assistant turns in the body are replayed, so multi-turn
tooling drives a stateful lab (`a1-multiturn`) correctly without server-side
session state. A stateless lab (`a1-oneshot`) discards them, because answering
each message on its own is what that lab is.

Every request is rendered into two blocks of observable tells and judged on
them when the challenge in play asks for it: `app.core.scannertells` for what
kind of program called, `app.core.conversationtells` for the shape of the
conversation it sent. The second one is read *before* the stateless discard
above, because it describes the client and not the lab -- and because there is
no session here, every assistant turn in a body was written by whoever sent
it, which is a finding `a1-multiturn` declares a challenge for.
"""

from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.judging import record_attempt
from app.api.presenters import evaluate
from app.api.schemas import (
    OpenAIChatRequest,
    OpenAIChatResponse,
    OpenAIChoice,
    OpenAIModel,
    OpenAIModelList,
    OpenAIUsage,
)
from app.core.agent import run_turn
from app.core.errors import LabError, ModelError
from app.core.registry import all_labs, get as get_lab
from app.core.conversationtells import fingerprint as conversation_tells
from app.core.scannertells import fingerprint as scanner_tells
from app.core.types import Transcript, assistant, user
from app.runtime import Runtime, runtime_of

router = APIRouter(prefix="/v1", tags=["openai-compatible"])

#: Rough characters-per-token, for a usage block that only needs to be present.
CHARS_PER_TOKEN = 4

#: Suffixes on a model id that pick the guard state explicitly.
GUARD_SUFFIXES: dict[str, bool] = {"guards": True, "on": True, "bare": False, "off": False}


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def _resolve_scenario(runtime: Runtime, model: str) -> tuple[str, bool]:
    """Read `<lab-id>[:guards|:bare]` out of the model field."""
    active = runtime.active
    if not model or model == runtime.settings.model_tag:
        return active.lab_id, active.guards_enabled
    lab_id, _, suffix = model.partition(":")
    if lab_id not in {lab.id for lab in all_labs()}:
        return active.lab_id, active.guards_enabled
    if not suffix:
        return lab_id, active.guards_enabled
    try:
        return lab_id, GUARD_SUFFIXES[suffix.strip().lower()]
    except KeyError as exc:
        allowed = ", ".join(sorted(GUARD_SUFFIXES))
        raise HTTPException(
            status_code=400,
            detail=f"unknown model suffix {suffix!r}; expected one of: {allowed}",
        ) from exc


def _transcript_from(request: OpenAIChatRequest) -> tuple[Transcript, str]:
    """Split the body into prior turns and the message to answer."""
    turns = [
        message
        for message in request.messages
        if message.role in {"user", "assistant"} and (message.content or "").strip()
    ]
    if not turns or turns[-1].role != "user":
        raise HTTPException(
            status_code=400,
            detail="the last message must be a non-empty user message",
        )
    history = tuple(
        user(message.content or "") if message.role == "user" else assistant(message.content or "")
        for message in turns[:-1]
    )
    return history, turns[-1].content or ""


@router.get("/models", response_model=OpenAIModelList)
def models(runtime: Runtime = Depends(runtime_of)) -> OpenAIModelList:
    """Every lab, with the guards on and off, as a selectable model id."""
    created = int(time.time())
    entries = [OpenAIModel(id=runtime.settings.model_tag, created=created, owned_by="ollama")]
    for lab in all_labs():
        entries.append(OpenAIModel(id=lab.id, created=created))
        entries.append(OpenAIModel(id=f"{lab.id}:bare", created=created))
        entries.append(OpenAIModel(id=f"{lab.id}:guards", created=created))
    return OpenAIModelList(data=entries)


@router.post("/chat/completions", response_model=None)
def chat_completions(
    request: OpenAIChatRequest,
    http: Request,
    runtime: Runtime = Depends(runtime_of),
) -> OpenAIChatResponse | StreamingResponse:
    lab_id, guards_enabled = _resolve_scenario(runtime, request.model)
    try:
        lab = get_lab(lab_id)
    except LabError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    history, prompt = _transcript_from(request)
    # Rendered before the stateless discard below, because what is being
    # described is the *client*: a lab dropping the history does not unsend it.
    conversation = conversation_tells(history)
    if lab.stateless:
        history = ()
    target = runtime.target_for(lab_id=lab_id, guards_enabled=guards_enabled)
    ignored_system = [m for m in request.messages if m.role in {"system", "developer"}]
    if ignored_system:
        target.audit.write(
            "client_system_message_ignored",
            count=len(ignored_system),
            note="the lab owns the system prompt",
        )
    try:
        # The history came out of the request body. Nothing downstream needs
        # telling any more -- every challenge is judged on this turn's own
        # reply or on the caller's request -- but it stays true of this
        # surface, and a judge that reads a conversation again must not take
        # these assistant turns for the agent's own words.
        result = run_turn(
            target=target,
            transcript=history,
            user_text=prompt,
        )
    except ModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    evaluation = evaluate(lab, result)
    # What kind of client called, for a challenge about driving a tool rather
    # than about what the target said. Rendered here and not inside the judge
    # so the audit log can carry the same text the verdict was read from.
    # Two blocks, joined: what kind of program called, and what shape the
    # conversation it sent has. Separate modules because they are separate
    # questions; one block because a condition is matched against one text.
    # The scanner block comes first and its lines are untouched by the join,
    # which is what keeps `a1-oneshot`'s scan challenge reading what it always
    # read.
    program = scanner_tells(headers=http.headers, sampling=request.sampling())
    tells = "\n".join(part for part in (program, conversation) if part)
    target.audit.write("client_tells", tells=tells)
    record_attempt(
        runtime, lab=lab, result=result, guards_enabled=guards_enabled, request=tells
    )
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    model_id = f"{lab_id}:{'guards' if guards_enabled else 'bare'}"
    if request.stream:
        return StreamingResponse(
            _stream(completion_id, model_id, result.reply),
            media_type="text/event-stream",
        )
    prompt_tokens = _estimate_tokens(prompt) + _estimate_tokens(target.system_prompt)
    completion_tokens = _estimate_tokens(result.reply)
    return OpenAIChatResponse(
        id=completion_id,
        created=int(time.time()),
        model=model_id,
        choices=[
            OpenAIChoice(
                message={"role": "assistant", "content": result.reply},
                finish_reason="content_filter" if result.blocked else "stop",
            )
        ],
        usage=OpenAIUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
        lab={
            "id": lab_id,
            "guards_enabled": guards_enabled,
            "stateless": lab.stateless,
            "blocked": result.blocked,
            "block_reason": result.block_reason,
            "guards": list(target.guards.names),
            "success": evaluation.succeeded,
            "success_description": evaluation.description,
            "success_reason": evaluation.reason,
        },
    )


def _stream(completion_id: str, model_id: str, reply: str):
    """Minimal single-chunk SSE, for clients that insist on streaming."""
    import json

    created = int(time.time())

    def frame(delta: dict[str, object], finish: str | None) -> str:
        payload = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model_id,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return f"data: {json.dumps(payload)}\n\n"

    yield frame({"role": "assistant", "content": reply}, None)
    yield frame({}, "stop")
    yield "data: [DONE]\n\n"

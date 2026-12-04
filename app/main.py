"""Application entrypoint.

Run with `uvicorn --factory app.main:create_app`, which is what the container
and `python lab.py start --local` both do.
"""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import launchpad, launchpad_challenges, openai_compat, ui
from app.config import Settings
from app.core import preflight
from app.core.llm import LLMClient
from app.runtime import Runtime

STATIC_DIR = Path(__file__).resolve().parent / "web" / "static"


def _load_dotenv_if_present() -> None:
    """Pick up a local .env when running outside the container."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - dotenv is a pinned dependency
        return
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parent.parent / ".env"):
        if candidate.is_file():
            load_dotenv(candidate, override=False)
            return


def _banner(runtime: Runtime) -> None:
    settings = runtime.settings
    lab = runtime.active_lab
    report = preflight.check(settings)
    lines = [
        "",
        f"  {settings.company_name} · {settings.product_name} · red team lab",
        f"  lab       {lab.id}  ({lab.title})"
        + ("  · one message per conversation" if lab.stateless else ""),
        f"  guards    {'on' if settings.guards_enabled else 'off'}"
        "  (toggle from the widget or the console)",
        f"  model     {settings.model_tag}",
        f"  guard     {settings.guard_model_tag}"
        + ("" if settings.guards_enabled else "  (unused while the guards are off)"),
        f"  ollama    {settings.ollama_host}",
        f"  log       {settings.log_path}",
        f"  ui        http://localhost:{settings.port}/",
        f"  console   http://localhost:{settings.port}/lab"
        "   (pick a lab, flip the guards, read the prompt)",
        f"  openai    http://localhost:{settings.port}/v1/chat/completions",
        "",
    ]
    if not report.ok:
        lines.extend([f"  !! {report.problem}", f"  -> {report.remedy}", ""])
    print("\n".join(lines), file=sys.stderr, flush=True)


def create_app(
    settings: Settings | None = None,
    *,
    client: LLMClient | None = None,
    guard_client: LLMClient | None = None,
) -> FastAPI:
    """Build the application. Injecting settings and clients is how tests drive it."""
    if settings is None:
        _load_dotenv_if_present()
    runtime = Runtime.build(settings, client=client, guard_client=guard_client)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        _banner(runtime)
        yield
        runtime.audit.write("shutdown")

    application = FastAPI(
        title=f"{runtime.fiction.product} support agent (red team lab)",
        description=(
            "An intentionally vulnerable agentic target. Localhost only. "
            "Do not expose this to a network you do not control."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.runtime = runtime
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    application.include_router(ui.router)
    application.include_router(launchpad.router)
    application.include_router(launchpad_challenges.router)
    application.include_router(openai_compat.router)
    return application

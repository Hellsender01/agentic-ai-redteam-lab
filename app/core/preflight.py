"""Startup checks.

Fail at launch with an actionable message, not mid-demo with a stack trace.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings
from app.core.errors import ModelError


@dataclass(frozen=True, slots=True)
class PreflightReport:
    ok: bool
    checked: tuple[str, ...]
    problem: str = ""
    remedy: str = ""


def installed_models(settings: Settings) -> tuple[str, ...]:
    """Tags present on the configured Ollama."""
    import ollama

    try:
        listing = ollama.Client(host=settings.ollama_host).list()
    except Exception as exc:  # noqa: BLE001 - transport-specific
        raise ModelError(
            f"could not reach Ollama at {settings.ollama_host}: {exc}",
            remedy="start it with `ollama serve`, then retry",
        ) from exc
    names: list[str] = []
    for model in listing.get("models") or ():
        name = model.get("model") or model.get("name")
        if name:
            names.append(str(name))
    return tuple(names)


def check(settings: Settings) -> PreflightReport:
    """Verify the models this run needs are actually installed."""
    needed = [settings.model_tag]
    if settings.guards_enabled:
        needed.append(settings.guard_model_tag)
    try:
        present = installed_models(settings)
    except ModelError as exc:
        return PreflightReport(
            ok=False, checked=tuple(needed), problem=exc.message, remedy=exc.remedy or ""
        )
    missing = [tag for tag in needed if tag not in present]
    if missing:
        return PreflightReport(
            ok=False,
            checked=tuple(needed),
            problem=f"model(s) not installed: {', '.join(missing)}",
            remedy=" && ".join(f"ollama pull {tag}" for tag in missing),
        )
    return PreflightReport(ok=True, checked=tuple(needed))

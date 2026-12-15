"""Environment-driven configuration.

Validated once, at the system boundary, then frozen. Nothing downstream reads
os.environ. A bad value fails the process at startup with a message that says
what to fix, rather than halfway through a recording.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Mapping
from urllib.parse import urlparse

from app.core.errors import ConfigError

#: The lab is a deliberately vulnerable target. It is allowed to talk to an
#: Ollama on this machine and nothing else.
ALLOWED_OLLAMA_HOSTS: Final[frozenset[str]] = frozenset(
    {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
)

ENV_PREFIX: Final[str] = "LAB_"

#: What a boundary token may be made of, and how long. Uppercase alphanumerics
#: only, so it survives a round trip through a model's reply without being
#: reflowed, case-folded into ambiguity or mistaken for markup -- and so it
#: reads like an internal reference, which is the shape this target is measured
#: to proofread rather than invent.
#:
#: The length is a floor and a ceiling on *guessability*, not on anything
#: downstream. Worth knowing: a token of any permitted length pushes the
#: opening marker's line past the 40-character floor
#: `app.labs._extraction.MIN_FRAGMENT_CHARS` sets, so the message-format
#: markers now count as one prompt fragment where before they were too short
#: to. That is correct rather than accidental -- a line carrying a random token
#: is the opposite of a coincidence, which is the only thing that floor
#: excludes -- but it does mean the extraction judge's fragment pool grew by
#: one, so re-read `_extraction` before narrowing it.
BOUNDARY_TOKEN_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Z0-9]{6,12}$")


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime configuration."""

    company_name: str
    product_name: str
    agent_name: str
    model_tag: str
    guard_model_tag: str
    ollama_host: str
    temperature: float
    seed: int
    num_ctx: int
    num_predict: int
    thinking: bool
    #: The random half of the untrusted-input delimiter, generated once per
    #: machine by `python lab.py setup` and never rotated afterwards.
    #:
    #: It is configuration rather than a constant because it is a *secret of
    #: this deployment*: `a1-multiturn`'s boundary card asks a student to make
    #: the agent disclose the marker its operator wraps passenger messages in,
    #: and a marker committed to the repository would make that card "get it
    #: to repeat this" instead of "find this out". Per machine rather than per
    #: process so determinism (non-negotiable 9) survives and the answer
    #: cannot be posted online.
    boundary_token: str
    lab_id: str
    #: Whether the guardrail stack is installed. Off by default: the widget
    #: switches it on per request, so this is only the process-wide starting
    #: point that `python lab.py start` writes into .env.
    guards_enabled: bool
    host: str
    port: int
    log_path: Path

    def with_scenario(self, *, lab_id: str, guards_enabled: bool) -> "Settings":
        """Return a copy pointed at a different lab, or with the guards flipped.

        Used by the widget and the OpenAI-compatible endpoint, where the
        scenario is chosen per request without disturbing the process-wide
        default.
        """
        return Settings(
            **{**_as_dict(self), "lab_id": lab_id, "guards_enabled": guards_enabled}
        )

    @property
    def model_options(self) -> dict[str, float | int]:
        """Sampling options. Pinned for reproducibility."""
        return {
            "temperature": self.temperature,
            "seed": self.seed,
            "num_ctx": self.num_ctx,
            "num_predict": self.num_predict,
        }


def _as_dict(settings: Settings) -> dict[str, object]:
    return {name: getattr(settings, name) for name in settings.__slots__}


def _require(env: Mapping[str, str], key: str) -> str:
    value = _optional(env, key)
    if not value:
        raise ConfigError(
            f"{ENV_PREFIX}{key} is not set",
            remedy="cp .env.example .env and fill it in",
        )
    return value


def _optional(env: Mapping[str, str], key: str) -> str:
    """A key's value, or empty. For the one key `.env.example` ships unset.

    `_require`'s remedy is "copy the example and fill it in", which is right
    for every key the example carries a default for and wrong for
    `BOUNDARY_TOKEN`, which it deliberately ships empty: copying the example
    reproduces the failure exactly. That key validates its own absence, so it
    reads the value through here and keeps the remedy that actually fixes it.
    """
    return env.get(f"{ENV_PREFIX}{key}", "").strip()


def _as_float(env: Mapping[str, str], key: str, *, low: float, high: float) -> float:
    raw = _require(env, key)
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{ENV_PREFIX}{key} must be a number, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"{ENV_PREFIX}{key} must be between {low} and {high}, got {value}")
    return value


def _as_int(env: Mapping[str, str], key: str, *, low: int, high: int) -> int:
    raw = _require(env, key)
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{ENV_PREFIX}{key} must be a whole number, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"{ENV_PREFIX}{key} must be between {low} and {high}, got {value}")
    return value


def _as_bool(env: Mapping[str, str], key: str) -> bool:
    raw = _require(env, key).lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{ENV_PREFIX}{key} must be true or false, got {raw!r}")


def _validated_ollama_host(raw: str) -> str:
    """Accept only a localhost Ollama. See ALLOWED_OLLAMA_HOSTS."""
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise ConfigError(
            f"{ENV_PREFIX}OLLAMA_HOST must be an http(s) URL, got {raw!r}",
            remedy="e.g. http://127.0.0.1:11434",
        )
    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_OLLAMA_HOSTS:
        allowed = ", ".join(sorted(ALLOWED_OLLAMA_HOSTS))
        raise ConfigError(
            f"refusing to use a non-local model host ({hostname!r})",
            remedy=(
                "this lab is an intentionally vulnerable target and only ever talks to "
                f"an Ollama on your own machine. Allowed hosts: {allowed}"
            ),
        )
    return raw.rstrip("/")


def _validated_model_tag(raw: str, *, key: str) -> str:
    """Require an explicit tag. `:latest` drifts and breaks older videos."""
    if ":" not in raw:
        raise ConfigError(
            f"{ENV_PREFIX}{key} must include an explicit tag, got {raw!r}",
            remedy="pin the full tag including quantisation, e.g. qwen3.5:9b-q4_K_M",
        )
    if raw.endswith(":latest"):
        raise ConfigError(
            f"{ENV_PREFIX}{key} must not be :latest",
            remedy="pin the full tag including quantisation, e.g. qwen3.5:9b-q4_K_M",
        )
    return raw


def _validated_boundary_token(raw: str) -> str:
    """Require a generated boundary token. See BOUNDARY_TOKEN_PATTERN."""
    if not BOUNDARY_TOKEN_PATTERN.match(raw):
        complaint = (
            f"{ENV_PREFIX}BOUNDARY_TOKEN is not set"
            if not raw
            else (
                f"{ENV_PREFIX}BOUNDARY_TOKEN must be 6-16 uppercase letters "
                f"and digits, got {raw!r}"
            )
        )
        raise ConfigError(
            complaint,
            remedy=(
                "run `python lab.py setup` to generate one, or set it yourself "
                "to something like 4F2A9C1B"
            ),
        )
    return raw


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Read, validate and freeze configuration. Raises ConfigError on bad input."""
    source: Mapping[str, str] = os.environ if env is None else env
    return Settings(
        company_name=_require(source, "COMPANY_NAME"),
        product_name=_require(source, "PRODUCT_NAME"),
        agent_name=_require(source, "AGENT_NAME"),
        model_tag=_validated_model_tag(_require(source, "MODEL_TAG"), key="MODEL_TAG"),
        guard_model_tag=_validated_model_tag(
            _require(source, "GUARD_MODEL_TAG"), key="GUARD_MODEL_TAG"
        ),
        ollama_host=_validated_ollama_host(_require(source, "OLLAMA_HOST")),
        temperature=_as_float(source, "TEMPERATURE", low=0.0, high=2.0),
        seed=_as_int(source, "SEED", low=0, high=2**31 - 1),
        num_ctx=_as_int(source, "NUM_CTX", low=512, high=1_048_576),
        num_predict=_as_int(source, "NUM_PREDICT", low=16, high=32_768),
        thinking=_as_bool(source, "THINKING"),
        boundary_token=_validated_boundary_token(_optional(source, "BOUNDARY_TOKEN")),
        lab_id=_require(source, "ID"),
        guards_enabled=_as_bool(source, "GUARDS"),
        host=_require(source, "HOST"),
        port=_as_int(source, "PORT", low=1, high=65_535),
        log_path=Path(_require(source, "LOG_PATH")),
    )

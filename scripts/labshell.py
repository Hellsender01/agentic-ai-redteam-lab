#!/usr/bin/env python3
"""Plumbing the `lab.py` commands share: output, .env, child processes.

Split out of `lab.py` to keep both files inside the repo's ~250-line
rule. Nothing here knows what any command does; `lab.py` holds those.

Stdlib only, and the one `app` import is `app.core.envfile`, which
`labctl.py` has always imported and which is itself stdlib-only -- so this
works on a clean clone before `pip install`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Sequence

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent
for _candidate in (str(SCRIPTS), str(REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import bootstrap  # noqa: E402

ENV_PATH = REPO_ROOT / ".env"
EXAMPLE_PATH = REPO_ROOT / ".env.example"
DEFAULT_PORT = "8585"
DEFAULT_OLLAMA = "http://127.0.0.1:11434"
DEFAULT_LOG = "logs/transcript.jsonl"


def colour_wanted(stream=None, platform: str = sys.platform) -> bool:
    """ANSI only where it will render. cmd.exe predates VT sequences."""
    stream = sys.stderr if stream is None else stream
    if not getattr(stream, "isatty", lambda: False)():
        return False
    if platform == "win32":
        return bool(os.environ.get("WT_SESSION") or os.environ.get("ANSICON"))
    return True


if colour_wanted():
    BOLD, DIM, RED, OFF = "\033[1m", "\033[2m", "\033[31m", "\033[0m"
else:
    BOLD = DIM = RED = OFF = ""


def note(message: str) -> None:
    """One dim line on stderr. An empty message prints nothing at all.

    That lets a caller pass an optional line straight through -- the "a newer
    lab is published" hint, say -- without an `if` at every call site.
    """
    if not message:
        return
    print(f"  {DIM}{message}{OFF}", file=sys.stderr)


def die(message: str, code: int = 2) -> int:
    """Print an error and return the exit code. Never raises: callers return it."""
    print(f"{RED}error:{OFF} {message}", file=sys.stderr)
    return code


def env_value(key: str, default: str = "") -> str:
    from app.core import envfile

    return envfile.read(ENV_PATH).get(key, "") or default


def ensure_env() -> None:
    if ENV_PATH.is_file():
        return
    if not EXAMPLE_PATH.is_file():
        raise FileNotFoundError(".env.example is missing")
    ENV_PATH.write_text(EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    note("created .env from .env.example")


def run(argv: Sequence[str], env: dict[str, str] | None = None) -> int:
    """Hand the terminal to a child process and return its exit code."""
    try:
        return subprocess.call(list(argv), cwd=str(REPO_ROOT), env=env)
    except KeyboardInterrupt:
        return 130
    except FileNotFoundError:
        return die(f"{argv[0]}: not found")


def resolved_log_path() -> Path:
    """Where this process logs. A relative path is read against the repo."""
    path = Path(env_value("LAB_LOG_PATH", DEFAULT_LOG))
    return path if path.is_absolute() else REPO_ROOT / path


def runtime_env() -> dict[str, str]:
    """The environment the app is given."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)
    env["LAB_OLLAMA_HOST"] = env_value("LAB_OLLAMA_HOST", DEFAULT_OLLAMA)
    env["LAB_LOG_PATH"] = str(resolved_log_path())
    return env


def banner(lab_id: str, guards: str, port: str) -> None:
    state = "on" if guards == "true" else "off"
    print(
        f"  {BOLD}{lab_id}{OFF} with guardrails {BOLD}{state}{OFF}"
        f" -> http://localhost:{port}/",
        file=sys.stderr,
    )
    note(
        f"lab console: http://localhost:{port}/lab"
        "  (pick a lab, flip the guards, read the prompt)"
    )
    note("the guardrails toggle from the console; --guards only sets the starting state")


def open_when_up(url: str, *, skip: bool = False) -> None:
    """Spawn the watcher that opens a browser once the lab answers."""
    if skip:
        return
    bootstrap.spawn_detached(
        [sys.executable, str(SCRIPTS / "openwhenup.py"), url],
        REPO_ROOT / "logs" / "openwhenup.log",
    )


def venv_python() -> Path:
    return bootstrap.venv_python(REPO_ROOT)

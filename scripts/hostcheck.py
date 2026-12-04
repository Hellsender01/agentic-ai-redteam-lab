#!/usr/bin/env python3
"""What `python lab.py start` checks about this machine before it serves anything.

Stdlib only, and nothing here imports from `app`, so this runs on a clean
clone before a single dependency is installed. That is the whole point: a
student's first command has to be able to tell them what is missing.

Every check takes its side effects as arguments -- `run`, `which`, `http_ok`,
`spawn` -- so `tests/test_hostcheck.py` exercises the full flow against fakes
with no Ollama and no network.

Two rules this file keeps:

* **Report, never install.** A missing dependency gets the exact command that
  fixes it, printed for a human to run. Installing software on someone's
  machine without asking is not ours to do, and a test asserts the install
  strings only ever appear as advice.
* **Fail with the fix.** Every failing check carries a `remedy`. A check that
  says "ollama not found" and stops has told the student nothing they could
  not already see.

Not to be confused with `app/core/preflight.py`, which is the *runtime* check
the app makes at startup. That one imports `app.config` and the `ollama`
package, so it can only run once everything checked here has succeeded.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

#: The lab is written against 3.11+ syntax.
MIN_PYTHON: tuple[int, int] = (3, 11)

#: What the app has to be able to import before uvicorn will start. Lives
#: here rather than in `bootstrap.py` because `check_venv` is a question and
#: `ensure_venv` is an answer, and the question has to be askable on its own:
#: `setup` installs, `start` only checks.
RUNTIME_IMPORTS = "import fastapi, uvicorn, jinja2, dotenv, ollama, pydantic"

#: What to tell a student who has no Ollama, per platform. Advice only.
#: Every failure `start` can hit is fixed by the same command, so the remedy
#: says so rather than making a student assemble the steps themselves.
SETUP_REMEDY = "run: python lab.py setup"

#: Ollama's own one-liners, verbatim from its download page. Two of them
#: cover three platforms: macOS and Linux share `install.sh`, and Windows has
#: a PowerShell equivalent. Quoted rather than paraphrased so a student can
#: compare what we print against ollama.com before running it -- which is the
#: whole point, since both fetch a script and execute it.
#:
#: `winget install Ollama.Ollama` and `brew install ollama` both work and are
#: deliberately not used here: winget is absent on Windows 10 without App
#: Installer and on Store-blocked machines, and brew is not a given on macOS,
#: so each would need its own "and if that is missing" branch. The official
#: scripts need nothing but what the OS ships with.
OLLAMA_INSTALL: dict[str, str] = {
    "darwin": "curl -fsSL https://ollama.com/install.sh | sh",
    "linux": "curl -fsSL https://ollama.com/install.sh | sh",
    "win32": "irm https://ollama.com/install.ps1 | iex   (in PowerShell)",
}

#: Download sizes, so a twenty-minute wait is never a surprise. Advisory: a
#: tag missing here still pulls, it just does not get a size quoted.
MODEL_SIZES: dict[str, str] = {
    "qwen3.5:9b-q4_K_M": "6.6 GB",
    "qwen3.5:9b-nvfp4": "7.2 GB",
    "qwen3.5:4b-q4_K_M": "3.3 GB",
    "llama-guard3:8b-q4_K_M": "4.9 GB",
    "llama-guard3:1b-q8_0": "1.5 GB",
}


@dataclass(frozen=True)
class Tier:
    """A matched pair of models sized for a class of machine.

    Both tags are what `setup` writes into `.env` and then pulls. `start`
    never sees this -- it only ever reads the two tags `.env` already holds --
    so the tier is a `setup`-time choice that leaves no new config key behind.
    """

    name: str
    model_tag: str
    guard_tag: str
    blurb: str


#: The two profiles. `standard` is the original pair, measured to need ~12.7 GB
#: resident with the guards on; `lite` is the smaller pair that fits a machine
#: with 16 GiB or less (and, with the guards off, 8 GiB). Both targets are the
#: same Qwen family so their tool-calling behaviour matches in the later labs,
#: and both tiers share one guard taxonomy so a bypass reads the same way.
TIERS: dict[str, Tier] = {
    "standard": Tier(
        "standard",
        "qwen3.5:9b-q4_K_M",
        "llama-guard3:8b-q4_K_M",
        "the full-size models (needs more than 16 GiB of RAM)",
    ),
    "lite": Tier(
        "lite",
        "qwen3.5:4b-q4_K_M",
        "llama-guard3:1b-q8_0",
        "smaller models for 16 GiB or less (guards-on wants 16 GiB)",
    ),
}

#: Above this many GiB of physical RAM, `standard` is recommended; at or below
#: it, `lite`. 16 GiB machines get lite because the full pair swaps there with
#: the guards on. Compared in GiB (base 1024), which is how RAM is sold and
#: reported, so a "16 GB" stick lands on 16.0 and recommends lite.
STANDARD_MIN_GIB: float = 16.0


def tier_for(ram_gib: float) -> str:
    """Which tier to recommend for this much physical RAM."""
    return "standard" if ram_gib > STANDARD_MIN_GIB else "lite"


def physical_ram_gib(platform: str = sys.platform) -> float | None:
    """Total physical RAM in GiB, or None when it cannot be read.

    POSIX (macOS and Linux) answer from `sysconf`; Windows from
    `GlobalMemoryStatusEx` via ctypes. None is not an error to swallow -- it
    means `setup` must leave the configured model alone rather than guess.
    """
    try:
        if platform == "win32":
            import ctypes

            class _Mem(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _Mem()
            stat.dwLength = ctypes.sizeof(_Mem)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return None
            total = int(stat.ullTotalPhys)
        else:
            total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (ValueError, AttributeError, OSError):
        return None
    if total <= 0:
        return None
    return total / (1024**3)


@dataclass(frozen=True)
class Completed:
    """The part of a finished subprocess this module cares about."""

    code: int
    out: str

    @property
    def ok(self) -> bool:
        return self.code == 0


@dataclass(frozen=True)
class Check:
    """One thing that has to be true before the lab can serve."""

    name: str
    ok: bool
    detail: str = ""
    remedy: str = ""


@dataclass(frozen=True)
class Report:
    """Every check, in the order they were run."""

    checks: tuple[Check, ...]

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks)

    @property
    def failures(self) -> tuple[Check, ...]:
        return tuple(check for check in self.checks if not check.ok)

    def with_check(self, check: Check) -> "Report":
        """A new report; this one is never appended to."""
        return Report(self.checks + (check,))

    def render(self) -> str:
        lines = []
        for check in self.failures:
            lines.append(f"  {check.name}: {check.detail or 'not available'}")
            if check.remedy:
                lines.append(f"    fix: {check.remedy}")
        return "\n".join(lines)


# ── the real side effects, injected everywhere else ─────────────────────────


def run(argv: Sequence[str], timeout: float | None = 30.0) -> Completed:
    """Run a command and capture it. Never raises for a non-zero exit."""
    try:
        done = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return Completed(127, f"{argv[0]}: not found")
    except subprocess.TimeoutExpired:
        return Completed(124, f"{argv[0]}: timed out after {timeout}s")
    except OSError as exc:  # permissions, exec format, anything else
        return Completed(126, f"{argv[0]}: {exc}")
    return Completed(done.returncode, (done.stdout + done.stderr).strip())


def http_ok(url: str, timeout: float = 2.0) -> bool:
    """True when the URL answers at all. A lab host that 404s is still up."""
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            return True
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError):
        return False


def local_url(raw: str) -> str:
    """The configured Ollama URL, without a trailing slash to double up on.

    `app.config` has already refused anything but a host on this machine, so
    there is nothing to translate here -- only to tidy.
    """
    return raw.rstrip("/")


def download_size(tag: str) -> str:
    return MODEL_SIZES.get(tag, "unknown size")


# ── checks ──────────────────────────────────────────────────────────────────


def check_python(version: tuple[int, ...] = sys.version_info[:3]) -> Check:
    found = ".".join(str(part) for part in version)
    want = ".".join(str(part) for part in MIN_PYTHON)
    if tuple(version[:2]) >= MIN_PYTHON:
        return Check("python", True, found)
    return Check(
        "python",
        False,
        f"{found}, but the lab needs {want} or newer",
        remedy=f"install Python {want}+ from https://python.org/downloads",
    )


def check_venv(python: str, runner: Callable[..., Completed]) -> Check:
    """The lab's own `.venv`, with the pinned dependencies importable.

    Importing is the test rather than the directory existing, because a venv
    half-built by an interrupted `pip install` is the state that produces a
    baffling traceback from uvicorn ten seconds later.
    """
    if not Path(python).is_file():
        return Check(".venv", False, "not created", remedy=SETUP_REMEDY)
    done = runner([python, "-c", RUNTIME_IMPORTS])
    if done.ok:
        return Check(".venv", True, "dependencies present")
    return Check(".venv", False, "dependencies missing", remedy=SETUP_REMEDY)


def check_ollama_cli(which: Callable[[str], str | None], platform: str) -> Check:
    if which("ollama"):
        return Check("ollama", True, "found")
    advice = OLLAMA_INSTALL.get(platform, "download it from https://ollama.com/download")
    return Check("ollama", False, "not installed", remedy=advice)


def check_ollama_serving(probe: Callable[[str], bool], host: str) -> Check:
    url = f"{local_url(host)}/api/tags"
    if probe(url):
        return Check("ollama serving", True, local_url(host))
    return Check(
        "ollama serving",
        False,
        f"nothing answering at {local_url(host)}",
        remedy="start it with: ollama serve",
    )


def check_models(
    runner: Callable[..., Completed], tags: Iterable[str]
) -> tuple[Check, tuple[str, ...]]:
    """Which of `tags` Ollama already has. Returns the check and what is missing."""
    wanted = tuple(tags)
    listed = runner(["ollama", "list"])
    if not listed.ok:
        # A dead Ollama must not read as "every model is missing": that would
        # send the student into twelve gigabytes of pulls against nothing.
        return (
            Check(
                "models",
                False,
                listed.out or "could not list models",
                remedy="start it with: ollama serve",
            ),
            (),
        )
    have = {line.split()[0] for line in listed.out.splitlines()[1:] if line.split()}
    missing = tuple(tag for tag in wanted if tag not in have)
    if not missing:
        return Check("models", True, f"{len(wanted)} present"), ()
    sizes = ", ".join(f"{tag} ({download_size(tag)})" for tag in missing)
    return (
        Check("models", False, f"missing {sizes}", remedy=f"ollama pull {missing[0]}"),
        missing,
    )


def readiness(
    python: str,
    tags: Iterable[str],
    host: str,
    *,
    runner: Callable[..., Completed] = run,
    which: Callable[[str], str | None] = shutil.which,
    probe: Callable[[str], bool] = http_ok,
    platform: str = sys.platform,
) -> Report:
    """Is this machine ready to serve? Answers only; changes nothing.

    `setup` is what acts on a no. Keeping the two apart is the whole reason
    `start` is fast and predictable: it never pulls twelve gigabytes because
    somebody typed the wrong command, and it never leaves a student watching
    an install they did not ask for.

    Short-circuits for the same reason `bootstrap` does -- a dead Ollama must
    not be reported as "every model is missing" and send someone into a pull
    against nothing.
    """
    report = Report(()).with_check(check_python())
    if not report.ok:
        return report
    report = report.with_check(check_venv(python, runner))
    if not report.ok:
        return report
    report = report.with_check(check_ollama_cli(which, platform))
    if not report.ok:
        return report
    report = report.with_check(check_ollama_serving(probe, host))
    if not report.ok:
        return report
    return report.with_check(check_models(runner, tags)[0])


# ── the fixes we are allowed to make ────────────────────────────────────────


def ollama_models(host: str, timeout: float = 5.0) -> tuple[str, ...]:
    """Tags a live Ollama reports, straight from its API rather than the CLI."""
    try:
        with urllib.request.urlopen(f"{local_url(host)}/api/tags", timeout=timeout) as f:
            payload = json.load(f)
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError):
        return ()
    return tuple(model.get("name", "") for model in payload.get("models", []))


def default_which(name: str) -> str | None:
    return shutil.which(name)

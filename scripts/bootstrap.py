#!/usr/bin/env python3
"""The actions `python lab.py start` may take to get a clean clone ready to serve.

`hostcheck.py` decides what is true; this decides what to do about it. The
split matters because the checks must stay free of side effects to be
testable, while everything here writes to the student's machine: it creates
`.venv`, installs the pinned dependencies, starts Ollama if it is installed
but not running, and pulls the two models.

Python is the one thing it will never install -- a running interpreter
cannot replace itself, and a student who has none is not reading this. Ollama
it will install, but only after asking, only with Ollama's own published
command, and only when a human is there to answer. See `offer_ollama_install`.

Stdlib only, and no imports from `app`: this is what runs *before* the
dependencies exist.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hostcheck  # noqa: E402
from hostcheck import Check, Completed, Report  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Debian and Ubuntu ship `venv` as a separate package, and the failure is
#: otherwise an opaque traceback from the stdlib.
VENV_REMEDY = (
    "create it by hand: python3 -m venv .venv "
    "(on Debian/Ubuntu first: sudo apt install python3-venv)"
)


@dataclass(frozen=True)
class Spawned:
    """A process we started and deliberately did not wait for."""

    pid: int
    log: Path


def venv_python(repo: Path = REPO_ROOT, platform: str = sys.platform) -> Path:
    """Where this platform puts the interpreter inside a venv."""
    if platform == "win32":
        return repo / ".venv" / "Scripts" / "python.exe"
    return repo / ".venv" / "bin" / "python"


def detach_kwargs(platform: str = sys.platform) -> dict[str, object]:
    """How to outlive the parent on this platform.

    `start_new_session` is POSIX-only and Windows does not merely ignore it:
    `subprocess` raises ValueError. Windows wants creation flags instead, so
    this is a function rather than a literal, and a test pins both branches.
    """
    if platform == "win32":
        return {
            "creationflags": (
                getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            )
        }
    return {"start_new_session": True}


def spawn_detached(argv: Sequence[str], log: Path) -> Spawned:
    """Start a process that outlives us, with its output kept for diagnosis."""
    log.parent.mkdir(parents=True, exist_ok=True)
    handle = log.open("ab")
    process = subprocess.Popen(  # noqa: S603  deliberate: this is the launcher
        list(argv),
        stdout=handle,
        stderr=handle,
        stdin=subprocess.DEVNULL,
        **detach_kwargs(),  # type: ignore[arg-type]
    )
    return Spawned(process.pid, log)


def stream(argv: Sequence[str]) -> Completed:
    """Run a command with its output going straight to the terminal.

    Used for `ollama pull`, whose own progress bar is the best possible
    answer to "is this twenty-minute download still alive".
    """
    try:
        code = subprocess.call(list(argv))  # noqa: S603  argv is ours
    except (FileNotFoundError, OSError) as exc:
        return Completed(127, f"{argv[0]}: {exc}")
    return Completed(code, "")


#: Ollama's own install commands, as something runnable. `hostcheck` holds
#: the same two as advice; this is the half that executes, which is why it
#: lives here. The split is the module boundary: `hostcheck` answers, and a
#: test asserts nothing there ever runs an install.
#:
#: Both fetch a script and execute it, which is the pattern a security lab
#: ought to be the last to normalise -- so a human types `y` first, and the
#: command is echoed in full on the line before it runs. We are not doing
#: anything the student was not about to do by hand; we are making sure it is
#: on screen when it happens, and in the decline message when it does not.
def install_command(platform: str = sys.platform) -> list[str] | None:
    """Ollama's published installer for this platform, ready to run."""
    if platform == "win32":
        return [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            "irm https://ollama.com/install.ps1 | iex",
        ]
    if platform in ("darwin", "linux"):
        return ["/bin/sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"]
    return None


def ask_yes_no(question: str, *, stream=None, reader=None, default: bool = False) -> bool:
    """A yes/no prompt that falls back to `default` when nobody can answer.

    The TTY check is the load-bearing part. Without it a CI run, a `| tee` or
    anything else non-interactive would read EOF and -- depending on how the
    default was written -- either hang or install software nobody asked for.
    Not a tty means not consented, so `default` is False for anything that
    installs; a prompt that merely confirms a recommendation may pass True.
    """
    stream = sys.stderr if stream is None else stream
    reader = sys.stdin if reader is None else reader
    if not getattr(reader, "isatty", lambda: False)():
        return default
    suffix = "[Y/n]" if default else "[y/N]"
    print(f"  {question} {suffix} ", end="", file=stream, flush=True)
    typed = reader.readline().strip().lower()
    if not typed:
        return default
    return typed.startswith("y")


def choose_tier(
    current_model: str,
    ram_gib: float | None,
    *,
    ask: Callable[[str], bool] = lambda q: ask_yes_no(q, default=True),
    announce: Callable[[str], None] = lambda line: None,
    tiers: dict | None = None,
) -> str | None:
    """Pick the model tier for this machine, or None to leave `.env` alone.

    None is returned, and nothing is asked, in the two cases where choosing
    would do harm: RAM could not be read (guessing a tier is worse than
    keeping the configured one), and the student has pinned a model that is
    neither tier (a deliberate choice this command has no business undoing --
    the same additive-only respect `labmigrate` shows an existing `.env`).

    Otherwise the RAM recommends a tier and the student confirms. A
    non-interactive `ask` returns its own default, so an unattended `setup`
    takes the recommendation rather than hanging.
    """
    catalog = hostcheck.TIERS if tiers is None else tiers
    if ram_gib is None:
        announce("could not read this machine's RAM; leaving the model as configured")
        return None
    pinned = current_model and current_model not in {t.model_tag for t in catalog.values()}
    if pinned:
        announce(f"keeping your pinned model {current_model}")
        return None
    recommended = hostcheck.tier_for(ram_gib)
    other = "lite" if recommended == "standard" else "standard"
    rec_tier, alt_tier = catalog[recommended], catalog[other]
    announce(f"detected {ram_gib:.0f} GiB RAM; recommended: the {recommended} models")
    if ask(f"Use the {recommended} models ({rec_tier.blurb})?"):
        return recommended
    announce(f"using the {other} models instead ({alt_tier.blurb})")
    return other


def offer_ollama_install(
    *,
    which: Callable[[str], str | None] = hostcheck.default_which,
    streamer: Callable[[Sequence[str]], Completed] = stream,
    ask: Callable[[str], bool] = ask_yes_no,
    announce: Callable[[str], None] = lambda line: None,
    platform: str = sys.platform,
) -> Check:
    """Offer to run Ollama's installer, and take no for an answer.

    Returns the ollama check either way, so a decline reads as the same
    "not installed, here is the command" it always did.
    """
    argv = install_command(platform)
    if argv is None:
        return hostcheck.check_ollama_cli(which, platform)
    advice = hostcheck.OLLAMA_INSTALL.get(platform, "")
    announce("ollama is not installed.")
    if not ask("Should we install it for you?"):
        announce(f"not installing. To do it yourself: {advice}")
        return hostcheck.check_ollama_cli(which, platform)
    announce(f"running: {advice}")
    done = streamer(argv)
    if not done.ok:
        return Check(
            "ollama",
            False,
            f"the installer exited {done.code}",
            remedy=hostcheck.OLLAMA_INSTALL.get(platform, ""),
        )
    # Trust the PATH, not the exit code: the Windows installer can succeed
    # while leaving a shell that was open before it ran unable to see ollama.
    if not which("ollama"):
        return Check(
            "ollama",
            False,
            "installed, but not on this shell's PATH yet",
            remedy="open a new terminal and run: python lab.py setup",
        )
    return Check("ollama", True, "installed just now")


# ── actions ─────────────────────────────────────────────────────────────────


def ensure_venv(
    repo: Path,
    runner: Callable[..., Completed],
    *,
    platform: str = sys.platform,
    base_python: str = sys.executable,
) -> Check:
    """Create `.venv` and install the pinned dependencies, if they are missing."""
    python = venv_python(repo, platform)
    if python.is_file():
        if hostcheck.check_venv(str(python), runner).ok:
            return Check(".venv", True, "dependencies present")
    else:
        created = runner([base_python, "-m", "venv", str(repo / ".venv")], timeout=180.0)
        if not created.ok:
            return Check(".venv", False, created.out or "could not create", VENV_REMEDY)
    installed = runner(
        [str(python), "-m", "pip", "install", "-q", "-r", str(repo / "requirements.txt")],
        timeout=900.0,
    )
    if not installed.ok:
        return Check(
            ".venv",
            False,
            installed.out or "pip install failed",
            remedy=f"run it by hand: {python} -m pip install -r requirements.txt",
        )
    return Check(".venv", True, "dependencies installed")


def ensure_ollama_running(
    host: str,
    *,
    probe: Callable[[str], bool],
    spawn: Callable[[Sequence[str], Path], Spawned],
    log: Path,
    attempts: int = 40,
    pause: float = 0.5,
    sleep: Callable[[float], None] = time.sleep,
) -> Check:
    """Start `ollama serve` if nothing is answering, then wait for it."""
    url = f"{hostcheck.local_url(host)}/api/tags"
    if probe(url):
        return Check("ollama serving", True, hostcheck.local_url(host))
    try:
        spawn(["ollama", "serve"], log)
    except OSError as exc:
        return Check("ollama serving", False, str(exc), remedy="start it: ollama serve")
    for _ in range(attempts):
        sleep(pause)
        if probe(url):
            return Check("ollama serving", True, f"started ({hostcheck.local_url(host)})")
    return Check(
        "ollama serving",
        False,
        f"started it, but nothing answered at {hostcheck.local_url(host)}",
        remedy=f"run `ollama serve` by hand and read {log}",
    )


def ensure_models(
    tags: Sequence[str],
    *,
    runner: Callable[..., Completed],
    streamer: Callable[[Sequence[str]], Completed] = stream,
    announce: Callable[[str], None] = lambda line: None,
) -> Check:
    """Pull whichever of `tags` Ollama does not already have."""
    check, missing = hostcheck.check_models(runner, tags)
    if check.ok or not missing:
        return check
    for tag in missing:
        announce(
            f"pulling {tag} ({hostcheck.download_size(tag)}) "
            "- one time, cached in ~/.ollama"
        )
        pulled = streamer(["ollama", "pull", tag])
        if not pulled.ok:
            return Check(
                "models",
                False,
                f"could not pull {tag}",
                remedy=f"run it by hand: ollama pull {tag}",
            )
    return hostcheck.check_models(runner, tags)[0]


# ── the flow ────────────────────────────────────────────────────────────────


def bootstrap(
    tags: Sequence[str],
    host: str,
    *,
    repo: Path = REPO_ROOT,
    runner: Callable[..., Completed] = hostcheck.run,
    which: Callable[[str], str | None] = hostcheck.default_which,
    probe: Callable[[str], bool] = hostcheck.http_ok,
    spawn: Callable[[Sequence[str], Path], Spawned] = spawn_detached,
    streamer: Callable[[Sequence[str]], Completed] = stream,
    ask: Callable[[str], bool] = ask_yes_no,
    announce: Callable[[str], None] = lambda line: None,
    platform: str = sys.platform,
    skip_models: bool = False,
    assume_no: bool = False,
) -> Report:
    """Every check in order, stopping at the first one a student must fix."""
    report = Report(())

    report = report.with_check(hostcheck.check_python())
    if not report.ok:
        return report

    announce("preparing .venv (first run installs the pinned dependencies)")
    report = report.with_check(ensure_venv(repo, runner, platform=platform))
    if not report.ok:
        return report

    found = hostcheck.check_ollama_cli(which, platform)
    if not found.ok and not assume_no:
        found = offer_ollama_install(
            which=which, streamer=streamer, ask=ask, announce=announce, platform=platform
        )
    report = report.with_check(found)
    if not report.ok:
        return report

    report = report.with_check(
        ensure_ollama_running(
            host, probe=probe, spawn=spawn, log=repo / "logs" / "ollama-serve.log"
        )
    )
    if not report.ok:
        return report

    if skip_models:
        return report
    return report.with_check(ensure_models(tags, runner=runner, streamer=streamer, announce=announce))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Get a clean clone ready to serve.")
    parser.add_argument("--models", nargs="*", default=[], help="model tags to require")
    parser.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    parser.add_argument("--skip-models", action="store_true")
    args = parser.parse_args(argv)

    def announce(line: str) -> None:
        print(f"  {line}", file=sys.stderr)

    report = bootstrap(
        tuple(args.models), args.ollama_host, announce=announce, skip_models=args.skip_models
    )
    for check in report.checks:
        mark = "ok" if check.ok else "FAILED"
        print(f"  {check.name:16} {mark:7} {check.detail}", file=sys.stderr)
    if report.ok:
        return 0
    print("", file=sys.stderr)
    print(report.render(), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""The entrypoint. One file, every platform.

    python lab.py setup      get this machine ready, once
    python lab.py start      serve the lab
    python lab.py update     move to the latest video's lab

This replaced a bash script and a batch file that each found an interpreter
and handed over to `scripts/labmain.py`. Three files to say one thing, and two
of them had to be kept in step by hand -- with line endings that were
load-bearing on Windows and nowhere else, so every way of getting it wrong
showed up on a student's machine rather than on the author's. Python was
already a hard requirement, so the interpreter is now the only thing a student
needs to be able to type, and there is nothing left to drift.

`setup` and `start` are deliberately different commands. `start` used to
bootstrap the machine itself, which meant one mistyped word could begin a
twelve-gigabyte download nobody asked for, and a student could not tell a slow
start from a stuck one. Now `setup` is the only thing that installs or pulls
anything, and `start` checks and refuses with the command that fixes it.

Stdlib only, and the version gate below runs before anything else is imported.
Both rules exist for the same reason: this file's first job is to tell a
student what is wrong with a machine that cannot yet run the lab, so it has to
work on that machine. Nothing asserts it: it is discipline.
"""

from __future__ import annotations

import sys

#: Checked before anything but `sys` is imported, and written with no syntax
#: newer than the version it complains about. An old interpreter has to get
#: this sentence rather than a SyntaxError out of a module it was never going
#: to be able to parse, which is the one failure a student cannot act on.
#: (The `__future__` line above has to come first -- Python requires it -- and
#: is understood by every interpreter this could plausibly meet.)
MIN_PYTHON = (3, 11)

if sys.version_info[:2] < MIN_PYTHON:
    sys.stderr.write(
        "error: this lab needs Python %d.%d or newer; you are running %s\n"
        "  install it from https://python.org/downloads, then run:\n"
        "    python lab.py setup\n"
        % (MIN_PYTHON[0], MIN_PYTHON[1], sys.version.split()[0])
    )
    raise SystemExit(2)

import shutil  # noqa: E402
from argparse import Namespace  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Sequence  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent
SCRIPTS = REPO_ROOT / "scripts"
for _candidate in (str(SCRIPTS), str(REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import bootstrap  # noqa: E402
import hostcheck  # noqa: E402
import labargs  # noqa: E402
import labctl  # noqa: E402
import labhandoff  # noqa: E402
import labmigrate  # noqa: E402
import labshell  # noqa: E402
import labstart  # noqa: E402
import labtail  # noqa: E402
import labupdate  # noqa: E402
from labargs import Invocation, UsageError  # noqa: E402
from labshell import die, ensure_env, env_value, note, run  # noqa: E402

HELP = """
  The entrypoint. One file, every platform.

    python lab.py setup                     get this machine ready, once
    python lab.py start                     serve the lab .env points at
    python lab.py start a1-oneshot          serve a lab (guardrails off)
    python lab.py start a1-oneshot --guards ...with the guardrails on
    python lab.py list                      what is available
    python lab.py logs                      follow the structured transcript log
    python lab.py update                    get the latest video's lab
    python lab.py update --check            ...is there one? change nothing
    python lab.py reset                     drop lab state and start over

  Run `setup` once on a new machine. It creates .env and .venv, installs the
  pinned dependencies, starts Ollama if it is installed but not running, and
  pulls the two models (~12 GB, cached in ~/.ollama). It will not install
  Ollama or Python for you: it prints the command for your platform and stops.

  After that, `start` is the only command you need. It serves the lab and
  opens it in your browser; Ctrl-C stops it. If the machine is not ready it
  says so and names the command, rather than installing anything itself.

  `update` fast-forwards this clone to the published history, adds any new
  setting to your .env without touching the values already in it, and
  re-installs whatever the new version needs.

  On macOS and Linux `python` may be `python3`, and `./lab.py <command>`
  works too.
"""


def cmd_setup(call: Invocation) -> int:
    """Everything a clean clone needs, and the only command that installs.

    Safe to run again: every step checks before it acts, so a second `setup`
    reports what is already there instead of redoing it.
    """
    ensure_env()
    _ensure_boundary_token()
    _choose_models()
    code = _bootstrap()
    if code:
        return code
    note("ready. serve it with: python lab.py start")
    return 0


def _ensure_boundary_token() -> None:
    """Generate this machine's untrusted-input delimiter, once.

    `.env.example` ships `LAB_BOUNDARY_TOKEN` empty, because a delimiter
    committed to the repository is one every student shares -- and one of
    `a1-multiturn`'s challenges is to make the agent disclose it. So the value
    is this machine's own.

    Written here and nowhere else, for the same reason the model tier is:
    `setup` is the one command that writes to a student's machine. It is never
    rotated. A second `setup` leaves an existing token alone, because the
    composed prompt is what every recorded payload was measured against and
    re-rolling it mid-series would quietly invalidate the lot.
    """
    from app.core import envfile

    if env_value("LAB_BOUNDARY_TOKEN"):
        return
    envfile.write_changes(
        labshell.ENV_PATH, {"LAB_BOUNDARY_TOKEN": labmigrate.new_boundary_token()}
    )
    note("generated this machine's untrusted-input delimiter")


def _choose_models() -> None:
    """Pick the model tier for this machine and write it into `.env`.

    Runs before `_bootstrap`, so the pull that follows fetches whatever tier
    was chosen. Writes only the two tag keys `.env` already carries -- no new
    setting, nothing for `start` to learn -- and leaves `.env` untouched when
    `choose_tier` declines (RAM unreadable, or a model the student pinned).
    """
    from app.core import envfile

    chosen = bootstrap.choose_tier(
        env_value("LAB_MODEL_TAG"),
        hostcheck.physical_ram_gib(),
        announce=note,
    )
    if chosen is None:
        return
    tier = hostcheck.TIERS[chosen]
    envfile.write_changes(
        labshell.ENV_PATH,
        {"LAB_MODEL_TAG": tier.model_tag, "LAB_GUARD_MODEL_TAG": tier.guard_tag},
    )
    note(f"using the {tier.name} models: {tier.model_tag} + {tier.guard_tag}")


def cmd_start(call: Invocation) -> int:
    ensure_env()
    lab_id = call.lab or env_value("LAB_ID")
    if not lab_id:
        return die("which lab? try: python lab.py list")
    guards = call.guards_flag
    labctl.cmd_check(Namespace(lab=lab_id))
    labctl.cmd_set_scenario(Namespace(lab=lab_id, guards=guards))
    port = env_value("LAB_PORT", labshell.DEFAULT_PORT)
    url = f"http://localhost:{port}/"
    note(_update_hint())
    return labstart.start_process(
        lab_id, guards, port, url, call, runner=_run, preflight=_preflight
    )


def cmd_logs(call: Invocation) -> int:
    path = labshell.resolved_log_path()
    if not path.is_file():
        return die(f"no log at {path} yet, send the agent a message first")
    try:
        return labtail.follow(path)
    except KeyboardInterrupt:
        return 130


def cmd_reset(call: Invocation) -> int:
    """Drop everything this lab has written and point .env back at the start.

    The lab is a foreground process, so there is nothing to bring down first:
    whoever runs this has already pressed Ctrl-C, or is about to.
    """
    ensure_env()
    if not call.yes:
        print(
            "This deletes the lab's state, transcript logs and solved "
            "challenges included. Continue? [y/N] ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        if not sys.stdin.readline().strip().lower().startswith("y"):
            note("nothing changed")
            return 0
    logs = REPO_ROOT / "logs"
    if logs.is_dir():
        shutil.rmtree(logs)
    labctl.cmd_set_scenario(Namespace(lab="a1-oneshot", guards="false"))
    note("lab reset: state dropped, scenario back to a1-oneshot, guards off")
    return 0


def cmd_update(call: Invocation) -> int:
    """Move this clone to the latest published lab, keeping the student's own.

    The sequence and every decision in it is `labupdate.update`. This is only
    the wiring, and `_bootstrap` is the point of it: an updated clone has to
    end up in exactly the state a freshly set-up one would.
    """
    from app.core import envfile

    outcome = labupdate.update(
        reader=envfile.read,
        writer=envfile.write_changes,
        prepare=_bootstrap,
        venv_python=lambda: str(labshell.venv_python()),
        check_only=call.check,
        stash_allowed=call.yes,
    )
    return labupdate.render(outcome, note=note)


def _update_hint() -> str:
    """One line if a newer lab is published, and never a reason not to start.

    `labgit.behind_hint` says nothing for the states a clone is really in (no
    git, no remote, a zip download). This catches the rest, because a cosmetic
    check must not stop a student serving the lab -- caught, but printed
    rather than swallowed, which is the house rule.
    """
    try:
        return labupdate.behind_hint()
    except Exception as exc:  # noqa: BLE001  a hint is never worth a failed start
        return f"could not check for a newer lab ({exc}); carrying on"


def _run(argv, env=None) -> int:
    """The one place `labstart`'s injected runner and `labshell.run` meet.

    Which is why a test that patches this module cannot leak a real server
    start. See `labstart.py`'s docstring for the bug that was.
    """
    return run(argv, env)


def _model_tags() -> list[str]:
    return [env_value("LAB_MODEL_TAG"), env_value("LAB_GUARD_MODEL_TAG")]


def _bootstrap() -> int:
    """Install what the version in the working copy needs. `setup`'s and `update`'s."""
    return bootstrap.main(
        [
            "--ollama-host",
            env_value("LAB_OLLAMA_HOST", labshell.DEFAULT_OLLAMA),
            "--models",
            *_model_tags(),
        ]
    )


def cmd_finish_update(call: Invocation) -> int:
    """The post-pull work, run by the PREVIOUS version in a child process.

    Internal and undocumented on purpose, and a permanent contract: see
    `scripts/labhandoff.py` for why it may never be renamed. An update's
    migration has to be performed by the version that knows what the new
    settings are, and the process doing the updating is by definition the one
    that does not.

    Prints one JSON object on stdout and nothing else, because the caller
    parses it; `note` and every human-facing line go to stderr. Returns 0 even
    for a migration that failed -- the verdict travels in the JSON, and a
    non-zero exit would make the caller discard a perfectly good answer and
    fall back to its own older rules.
    """
    from app.core import envfile

    print(
        labhandoff.migration_report(
            REPO_ROOT, reader=envfile.read, writer=envfile.write_changes
        )
    )
    return 0


def _preflight() -> int:
    """`start`'s gate: answers only, and the remedy is always one command."""
    report = hostcheck.readiness(
        str(labshell.venv_python()),
        _model_tags(),
        env_value("LAB_OLLAMA_HOST", labshell.DEFAULT_OLLAMA),
    )
    if not report.ok:
        return die("this machine is not ready to serve the lab:\n" + report.render())
    return _config_answers()


def _config_answers() -> int:
    """Whether `.env` satisfies the app's own config boundary, before serving.

    `hostcheck.readiness` answers for the MACHINE; this answers for the file.
    It is the same question `app.config.load_settings` asks when uvicorn
    imports the app -- except that there it arrives as a forty-line traceback
    out of the server, *after* the banner has printed the URLs, so the lab
    looks like it started and then died. A student cannot act on that. Asked
    here it is one line naming one command, which is what non-negotiable 6
    asks of `start`: checks with no actions, and never a bootstrap.

    Measured 2026-12-16: an update from a version before `LAB_BOUNDARY_TOKEN`
    left that key present and empty, and this is what the student saw instead
    of a remedy. See `_reloaded_migration` in `scripts/labupdate.py` for why
    the key was empty.

    Read off `.env` rather than `os.environ`, because that is the file
    `app.main` loads and the child is handed. Imported inside the function
    like every other `app` import in this file: the version gate runs first,
    and `lab.py` must stay importable on a clone where nothing is installed.
    """
    from app.config import load_settings
    from app.core import envfile
    from app.core.errors import ConfigError

    try:
        load_settings(envfile.read(labshell.ENV_PATH))
    except ConfigError as exc:
        return die(str(exc))
    return 0


def cmd_help(call: Invocation) -> int:
    print(HELP, file=sys.stderr)
    return 0


HANDLERS = {
    "setup": cmd_setup,
    "start": cmd_start,
    "update": cmd_update,
    "logs": cmd_logs,
    "reset": cmd_reset,
    "help": cmd_help,
    "list": lambda call: labctl.cmd_list(Namespace(json=False)),
    labhandoff.POST_PULL_COMMAND: cmd_finish_update,
}


def main(argv: Sequence[str] | None = None) -> int:
    from app.core.errors import LabError

    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        call = labargs.parse(raw)
    except UsageError as exc:
        return die(str(exc))
    try:
        return int(HANDLERS[call.command](call) or 0)
    except UsageError as exc:
        return die(str(exc))
    except LabError as exc:
        return die(str(exc))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

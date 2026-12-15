#!/usr/bin/env python3
"""Crossing the version boundary in the middle of an update.

**An update runs the code it is updating.** Every module `python lab.py
update` imported was read from the tree as it stood *before* the
fast-forward, so every decision taken after the pull is the previous
version's. That shipped once as a real bug -- 2026-12-16, the release that
added `LAB_BOUNDARY_TOKEN`: the key arrived in `.env` empty, because the
`env_additions` that ran had never heard of the `GENERATED` map written to
fill it, and the app then refused to start at its own config boundary. It is
not specific to that key. Any future setting whose correct value is not the
example's default lands the same way.

So the work that has to know about the new version's settings is handed to a
CHILD process, which reads `lab.py` off the tree the pull just wrote.
`labmigrate.lab_ids` already crossed this boundary that way and said why; this
is the same move for the migration beside it.

**`POST_PULL_COMMAND` is a permanent contract.** The process that invokes it
is always the OLD version, so every future version has to keep accepting it
and keep printing this one JSON object. Renaming it silently breaks the one
hop it exists for, which is exactly how the bug above happened. `labargs`
keeps every documented spelling working for the same reason, and the command
is internal: `COMMANDS` does not advertise it and `HELP` does not list it.

The JSON is `{"ok": bool, "detail": str, "remedy": str, "added": [str]}` --
one `.env` check and the keys it appended, which is all the caller needs to
report. Stdout carries nothing else, because the caller parses it; everything
a human reads goes to stderr.

**`None` is the fallback, and it is the point.** A child that cannot be run,
or whose output cannot be read, leaves the caller to migrate in-process, which
is what it did before this module existed. An update that has already
fast-forwarded has to finish rather than die holding a half-updated clone, and
a student must never be worse off than before this file was added.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from hostcheck import Check, Completed

Runner = Callable[..., Completed]

#: The internal command the previous version calls after the pull. Never
#: rename it; see the module docstring.
POST_PULL_COMMAND = "finish-update"


def post_pull(
    runner: Runner, python: str, repo: Path, *, timeout: float = 120.0
) -> tuple[Check, tuple[str, ...]] | None:
    """Migrate `.env` in a child running the new code. None if it could not.

    Captured rather than streamed, which is safe only because this does no
    installing: the migration writes a few keys and prints one line. The
    install step deliberately stays with the caller, where its progress is
    still the student's to watch.
    """
    done = runner([python, str(repo / "lab.py"), POST_PULL_COMMAND], timeout=timeout)
    if not done.ok:
        return None
    return _parsed(done.out)


def _parsed(out: str) -> tuple[Check, tuple[str, ...]] | None:
    """The child's last stdout line as a check, or None if it is not one.

    Last line, not the whole of stdout, so a future version that prints
    something ahead of its report does not break the hop it cannot test.
    """
    try:
        payload = json.loads((out or "").strip().splitlines()[-1])
    except (ValueError, IndexError, AttributeError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("detail"), str):
        return None
    added = payload.get("added", [])
    if not isinstance(added, list):
        return None
    check = Check(
        ".env",
        bool(payload.get("ok", True)),
        payload["detail"],
        str(payload.get("remedy", "")),
    )
    return check, tuple(str(key) for key in added)

def migration_report(repo: Path, *, reader, writer) -> str:
    """The child's side of the contract: migrate `.env`, render the JSON.

    Here rather than in `lab.py` because this module *is* the contract, and a
    wire format whose two ends live in different files drifts at one end. The
    caller above parses exactly what this returns.
    """
    import labmigrate

    check, added = labmigrate.migrate_env(
        repo / ".env", repo / ".env.example", reader=reader, writer=writer
    )
    return json.dumps(
        {
            "ok": check.ok,
            "detail": check.detail,
            "remedy": check.remedy,
            "added": list(added),
        }
    )

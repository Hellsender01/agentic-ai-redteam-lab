#!/usr/bin/env python3
"""How `lab.py` reads its command line.

Hand-written rather than argparse, for one reason: the command line this has
to keep accepting is not argparse-shaped. The lab id is positional for some
commands and a flag for others (`python lab.py start a1-oneshot --guards`,
`python lab.py start --lab a1-oneshot`), and every spelling the checkpoints
wrote down has to keep working.

`payload` and `smoke` are gone (2026-12-04), with the payload files they read
and the release gate that ran them. They are not accepted as commands: a
command that exists and fails is worse than one that is absent, and a student
with `python lab.py payload a1-oneshot` in their shell history should be told
it is not a command rather than watch it error.

`extra` still collects flags this does not recognise. It used to forward them
to `smoke.py`; nothing reads them now, and it stays so that the documented
`--local` and anything else already typed is tolerated rather than fatal.

Stdlib only, and no imports from `app`: this is part of the entrypoint, which
runs before anything is installed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

COMMANDS = ("setup", "start", "list", "logs", "reset", "update", "help")

#: Commands also accepted spelled as a flag, because that is how they get
#: asked for. `--update` and `update` are the same thing; a bare
#: flag would otherwise fall through to `help`, which is a confusing answer to
#: a command that exists.
COMMAND_FLAGS = {"--update": "update", "--list": "list"}

#: Commands the student is never told about and must never lose. The process
#: that calls one is always the version BEFORE an update (see
#: `labhandoff.POST_PULL_COMMAND`), so dropping a name here breaks the one hop
#: it exists for, with nothing to catch it. Validated, never listed.
INTERNAL_COMMANDS = ("finish-update",)


class UsageError(Exception):
    """A command line that cannot be acted on. Carries what to do instead."""


@dataclass(frozen=True)
class Invocation:
    """One parsed command line. Frozen, like everything else in this repo."""

    command: str = "help"
    lab: str = ""
    #: None means "whatever .env already says"; `start` defaults it to off.
    guards: bool | None = None
    no_open: bool = False
    yes: bool = False
    #: `update --check`: report whether an update is waiting, apply nothing.
    check: bool = False
    #: Flags and words we do not recognise. Tolerated and unread; see above.
    extra: tuple[str, ...] = field(default_factory=tuple)

    @property
    def guards_flag(self) -> str:
        """The two-state value `.env` stores. Unset reads as off."""
        return "true" if self.guards else "false"


def parse(argv: Sequence[str]) -> Invocation:
    items = list(argv)
    command = "help"
    if items and not items[0].startswith("-"):
        command = items.pop(0)
    elif items and items[0] in COMMAND_FLAGS:
        command = COMMAND_FLAGS[items.pop(0)]

    lab = ""
    guards: bool | None = None
    no_open = yes = check = False
    extra: list[str] = []

    def take_lab(value: str) -> str:
        if lab and lab != value:
            raise UsageError(f"lab id given twice: {lab} and {value}")
        return value

    while items:
        token = items.pop(0)
        if token in ("-h", "--help"):
            return Invocation(command="help")
        if token == "--lab":
            if not items or items[0].startswith("-"):
                raise UsageError("--lab needs a lab id, e.g. --lab a1-oneshot")
            lab = take_lab(items.pop(0))
        elif token.startswith("--lab="):
            value = token.split("=", 1)[1]
            if not value:
                raise UsageError("--lab needs a lab id, e.g. --lab=a1-oneshot")
            lab = take_lab(value)
        elif token == "--guards":
            guards = True
        elif token == "--no-guards":
            guards = False
        elif token == "--local":
            # The lab only ever runs locally now. This used to be the explicit
            # spelling of "not in a container"; it is accepted and ignored so
            # that every `--local` already written down still runs.
            continue
        elif token == "--no-open":
            no_open = True
        elif token in ("--yes", "-y"):
            yes = True
        elif token in ("--check", "--dry-run"):
            check = True
        elif token in COMMAND_FLAGS and command == "help":
            # `--local --update` and the like: the flag is still the command.
            command = COMMAND_FLAGS[token]
        elif token == "--":
            extra.extend(items)
            items.clear()
        elif token.startswith("-"):
            extra.append(token)
        elif not lab:
            lab = token
        else:
            extra.append(token)

    if command not in COMMANDS + INTERNAL_COMMANDS:
        known = ", ".join(COMMANDS)
        raise UsageError(f"unknown command {command!r}. Try one of: {known}")

    return Invocation(
        command=command,
        lab=lab,
        guards=guards,
        no_open=no_open,
        yes=yes,
        check=check,
        extra=tuple(extra),
    )

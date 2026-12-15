#!/usr/bin/env python3
"""Helper for the the entrypoint.

Everything `lab.py` needs to know that lives in Python: which labs exist and
how to rewrite two keys in .env. Standard library only, so
`python lab.py list` works before anything is installed.

It used to print a lab's known-good payloads too (`cmd_payload`,
`_print_payload`). Both went on 2026-12-04 with `payloads/` itself: a lab
hands out an objective, not an answer, and a command that prints the message
is the same spoiler as a button that does.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core import envfile  # noqa: E402
from app.core.errors import LabError  # noqa: E402
from app.core.registry import get  # noqa: E402
from app.fiction.company import Fiction  # noqa: E402
from app.labs import discover  # noqa: E402

ENV_PATH = REPO_ROOT / ".env"
EXAMPLE_PATH = REPO_ROOT / ".env.example"

BOLD = "\033[1m"
DIM = "\033[2m"
OFF = "\033[0m"


#: Stand-in for an unconfigured delimiter token. `.env.example` ships
#: `LAB_BOUNDARY_TOKEN` empty and `python lab.py setup` fills it, so every
#: caller here can arrive before one exists -- a clean clone running `list`,
#: and `labmigrate.lab_ids`, which runs `list --json` on both sides of a pull
#: and must never fail an update. A lab whose judge reads the token refuses to
#: build without one, so this is what it gets. It is visibly not a secret, and
#: it never reaches a target: `app.config` requires the real value at the
#: boundary, so nothing can serve with this.
UNSET_BOUNDARY_TOKEN = "NOTCONFIGURED"


def _fiction() -> Fiction:
    """Build the fiction from .env, falling back to .env.example."""
    values = envfile.read(ENV_PATH) or envfile.read(EXAMPLE_PATH)
    return Fiction(
        company=values.get("LAB_COMPANY_NAME", "Larkspur Air"),
        product=values.get("LAB_PRODUCT_NAME", "Larkspur Skyline"),
        agent=values.get("LAB_AGENT_NAME", "Skyline Assist"),
        # Placeholder when unset, like the three above. See the constant.
        boundary_token=(
            values.get("LAB_BOUNDARY_TOKEN") or UNSET_BOUNDARY_TOKEN
        ),
    )


def _labs():
    return discover(_fiction())


def cmd_list(args: argparse.Namespace) -> int:
    labs = _labs()
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "id": lab.id,
                        "title": lab.title,
                        "summary": lab.summary,
                        "success": lab.success.description,
                        "stateless": lab.stateless,
                    }
                    for lab in labs
                ],
                indent=2,
            )
        )
        return 0
    current = envfile.read(ENV_PATH).get("LAB_ID", "")
    print()
    for lab in labs:
        marker = "●" if lab.id == current else " "
        print(f"  {marker} {BOLD}{lab.id:16}{OFF} {lab.title}")
        print(f"    {DIM}{lab.summary}{OFF}")
        print(f"    {DIM}win: {lab.success.description}{OFF}")
        # What one attempt *is*, which labs differ on and which decides what
        # the chat widget does: a one-shot lab ends the chat after one reply.
        if lab.stateless:
            print(f"    {DIM}one-shot: every message starts a new conversation{OFF}")
        else:
            print(f"    {DIM}multi-turn: the agent is shown the conversation so far{OFF}")
        challenges = len(lab.challenges)
        if challenges:
            print(f"    {DIM}{challenges} challenge{'' if challenges == 1 else 's'}{OFF}")
        print()
    print(f"  {DIM}start one with: python lab.py start <id> [--guards]{OFF}")
    print()
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    _labs()
    get(args.lab)
    return 0


def cmd_set_scenario(args: argparse.Namespace) -> int:
    _labs()
    get(args.lab)
    if not ENV_PATH.is_file():
        if not EXAMPLE_PATH.is_file():
            raise LabError("no .env and no .env.example to copy from")
        ENV_PATH.write_text(EXAMPLE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        print("  created .env from .env.example", file=sys.stderr)
    guards = "true" if args.guards == "true" else "false"
    envfile.write_changes(ENV_PATH, {"LAB_ID": args.lab, "LAB_GUARDS": guards})
    return 0


def cmd_env(args: argparse.Namespace) -> int:
    values = envfile.read(ENV_PATH)
    print(values.get(args.key, ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Internals for the python lab.py wrapper.")
    sub = parser.add_subparsers(dest="command", required=True)

    listing = sub.add_parser("list")
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=cmd_list)

    check = sub.add_parser("check")
    check.add_argument("lab")
    check.set_defaults(func=cmd_check)

    scenario = sub.add_parser("set-scenario")
    scenario.add_argument("lab")
    scenario.add_argument("guards", choices=["true", "false"])
    scenario.set_defaults(func=cmd_set_scenario)

    env = sub.add_parser("env")
    env.add_argument("key")
    env.set_defaults(func=cmd_env)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except LabError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

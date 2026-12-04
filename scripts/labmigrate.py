#!/usr/bin/env python3
"""What has to survive an update, and what a student is told changed.

`labupdate.py` moves the clone. This carries the student's own things across
it, and there are exactly two:

* **`.env` is theirs and is migrated, not replaced.** Config is external and
  `.env` is gitignored (non-negotiable 8), so a fast-forward updates
  `.env.example` and never touches `.env` -- and a video that adds a setting
  would then leave the app failing at its own config boundary, on a key the
  student has no way to know about. So every key the new `.env.example` has
  and `.env` does not is appended with the example's default, and every value
  already in `.env` is left exactly as it is. **Additive, always**: a student
  who re-pinned `LAB_MODEL_TAG` keeps their pin, and a setting that has been
  retired is reported rather than deleted.
* **Progress needs no migration and deliberately gets none.**
  `logs/progress.json` is keyed by lab id and challenge id and
  `progress.load` ignores a record it cannot parse, so a new lab's challenges
  appear unsolved, an old lab's ticks stay ticked, and a removed lab's records
  sit there harmlessly. This is worth knowing before anyone "tidies" that
  file: the tolerance is the migration.

Then there is the question a student actually asked by running the command --
*what do I have now that I did not have before* -- which is `lab_ids` and
`new_labs`.

Reading `.env`, writing it and asking whether it is there are all injected
rather than imported, so this module touches neither `app` nor the filesystem
and the whole of it is testable from dictionaries. `lab.py` passes
`app.core.envfile`'s functions in.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Mapping, Sequence

from hostcheck import Check, Completed

Runner = Callable[..., Completed]


def env_additions(example: Mapping[str, str], current: Mapping[str, str]) -> dict[str, str]:
    """Keys the new `.env.example` has that this `.env` does not.

    Additive by construction: a key already in `.env` is never in the result,
    whatever the example now says its default should be. A student who re-pinned
    the model keeps their pin, and a new video's new setting still arrives.
    """
    return {key: value for key, value in example.items() if key not in current}


def env_strays(example: Mapping[str, str], current: Mapping[str, str]) -> tuple[str, ...]:
    """Keys in `.env` the example no longer has. Reported, never removed.

    A retired setting is harmless -- `app/config.py` reads the keys it wants --
    and one of these may be a student's own addition.
    """
    return tuple(sorted(key for key in current if key not in example))


def migrate_env(
    env_path: Path,
    example_path: Path,
    *,
    reader: Callable[[Path], dict[str, str]],
    writer: Callable[[Path, Mapping[str, str]], object],
    exists: Callable[[Path], bool] = Path.is_file,
) -> tuple[Check, tuple[str, ...]]:
    """Append the new settings to `.env`. Returns the check and what was added.

    `exists` is injected for the same reason `reader` and `writer` are: the
    two files' *presence* is a third input, and a missing `.env` means
    something different from an empty one -- `python lab.py start` has not run yet, so
    it will copy the example wholesale and an update must not race it.
    """
    if not exists(example_path):
        missing = Check(
            ".env", False, ".env.example is missing", "restore it: git checkout .env.example"
        )
        return missing, ()
    example, current = reader(example_path), reader(env_path)
    if not exists(env_path):
        return Check(".env", True, "no .env yet; python lab.py start will create it"), ()
    additions = env_additions(example, current)
    if not additions:
        return Check(".env", True, "already has every setting this version wants"), ()
    writer(env_path, additions)
    added = tuple(sorted(additions))
    detail = f"added {len(added)} new setting(s): {', '.join(added)}"
    return Check(".env", True, detail), added


def lab_ids(runner: Runner, python: str, labctl: Path) -> tuple[str, ...]:
    """Which labs this working copy registers, read in a child process.

    A child, not an import, because this is called on both sides of a pull and
    an imported registry would still be the old one. `labctl.py list --json`
    needs no installed dependency, which is why it can answer before the
    re-bootstrap has run -- and an empty tuple when it cannot answer, because
    "which labs are new" is a courtesy and must never fail an update.
    """
    done = runner([python, str(labctl), "list", "--json"], timeout=60.0)
    if not done.ok:
        return ()
    try:
        entries = json.loads(done.out)
    except (ValueError, TypeError):
        return ()
    if not isinstance(entries, list):
        return ()
    return tuple(str(e.get("id", "")) for e in entries if isinstance(e, dict) and e.get("id"))


def new_labs(before: Sequence[str], after: Sequence[str]) -> tuple[str, ...]:
    """Labs this update added. Order follows `after`, which is teaching order."""
    known = set(before)
    return tuple(lab for lab in after if lab not in known)

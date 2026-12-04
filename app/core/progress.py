"""Which challenges have been solved.

The third place in the lab that holds mutable state, after `SessionStore` and
`ScenarioStore`, and a third one needs justifying. This one holds the only
thing neither of the others can: a record that outlives a conversation and a
restart. It keeps the same discipline as the other two. The
value is a frozen `Progress`, and the store only swaps one reference for
another under a lock.

Progress is state, not configuration, so it is written beside the transcript
log in the named volume and never into the repo. A file that cannot be read or
written is reported on stderr and the lab carries on in memory: losing a tick
on a scoreboard is not a reason to refuse a chat turn.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.challenge import Outcome

PROGRESS_FILENAME = "progress.json"


@dataclass(frozen=True, slots=True)
class Entry:
    """One challenge's record."""

    lab_id: str
    challenge_id: str
    solved: bool = False
    #: The outcome of the most recent attempt, or "" before the first. How
    #: many there have been is deliberately not counted: see `after`.
    #:
    #: The console no longer shows this (2026-12-04, with the record line
    #: under a challenge's title), and it stays for a reason the UI cannot
    #: give: "" against "missed" is the only thing that separates a turn that
    #: was judged and lost from a turn that was never judged at all. Drop it
    #: and `tests/test_challenges_api.py` can only assert `solved is False`,
    #: which a turn sent to another lab satisfies just as well.
    last: str = ""
    solved_at: str = ""

    def after(self, outcome: Outcome, *, now: str) -> "Entry":
        """A copy carrying this outcome. Solved is never taken back.

        Only the latest outcome is kept. An attempt *count* was held here and
        shown in the console, and it was dropped on purpose: it is a tally of
        how many tries a viewer needed, which is a score rather than a fact
        about the target, and it reads as one on camera.
        """
        newly = outcome is Outcome.SOLVED and not self.solved
        return replace(
            self,
            solved=self.solved or outcome is Outcome.SOLVED,
            last=outcome.value,
            solved_at=now if newly else self.solved_at,
        )


@dataclass(frozen=True, slots=True)
class Progress:
    """Every record, as an immutable value."""

    entries: tuple[Entry, ...] = ()

    def get(self, lab_id: str, challenge_id: str) -> Entry:
        for entry in self.entries:
            if entry.lab_id == lab_id and entry.challenge_id == challenge_id:
                return entry
        return Entry(lab_id=lab_id, challenge_id=challenge_id)

    def with_entry(self, updated: Entry) -> "Progress":
        others = tuple(
            entry
            for entry in self.entries
            if (entry.lab_id, entry.challenge_id) != (updated.lab_id, updated.challenge_id)
        )
        return Progress(entries=(*others, updated))

    def without_lab(self, lab_id: str | None) -> "Progress":
        """Drop one lab's records, or everything when no lab is named."""
        if lab_id is None:
            return Progress()
        return Progress(tuple(e for e in self.entries if e.lab_id != lab_id))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _warn(message: str) -> None:
    print(f"progress: {message}", file=sys.stderr, flush=True)


def _entry_from(raw: Any) -> Entry | None:
    """One stored record, or None if it is not shaped like one."""
    if not isinstance(raw, dict):
        return None
    lab_id, challenge_id = raw.get("lab_id"), raw.get("challenge_id")
    if not isinstance(lab_id, str) or not isinstance(challenge_id, str):
        return None
    return Entry(
        lab_id=lab_id,
        challenge_id=challenge_id,
        solved=raw.get("solved") is True,
        last=str(raw.get("last") or ""),
        solved_at=str(raw.get("solved_at") or ""),
    )


def load(path: Path) -> Progress:
    """Read stored progress. A missing or damaged file is an empty record."""
    if not path.is_file():
        return Progress()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _warn(f"could not read {path} ({exc}); starting with nothing solved")
        return Progress()
    raw_entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(raw_entries, list):
        _warn(f"{path} is not a progress file; starting with nothing solved")
        return Progress()
    entries = tuple(e for e in map(_entry_from, raw_entries) if e is not None)
    return Progress(entries=entries)


def dump(progress: Progress) -> str:
    return json.dumps(
        {
            "entries": [
                {
                    "lab_id": e.lab_id,
                    "challenge_id": e.challenge_id,
                    "solved": e.solved,
                    "last": e.last,
                    "solved_at": e.solved_at,
                }
                for e in progress.entries
            ]
        },
        indent=2,
    )


class ProgressStore:
    """The live record. Thread-safe; holds a reference, never mutates one."""

    __slots__ = ("_current", "_lock", "_path")

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._current = load(path) if path is not None else Progress()
        self._lock = threading.Lock()

    @classmethod
    def beside(cls, log_path: Path) -> "ProgressStore":
        """A store whose file sits next to the transcript log."""
        return cls(log_path.parent / PROGRESS_FILENAME)

    @property
    def current(self) -> Progress:
        with self._lock:
            return self._current

    def record(self, *, lab_id: str, challenge_id: str, outcome: Outcome) -> Entry:
        """Record one attempt's outcome and return the resulting record."""
        with self._lock:
            updated = self._current.get(lab_id, challenge_id).after(outcome, now=_utc_now())
            self._current = self._current.with_entry(updated)
            self._persist(self._current)
            return updated

    def reset(self, lab_id: str | None = None) -> Progress:
        """Forget one lab's progress, or all of it."""
        with self._lock:
            self._current = self._current.without_lab(lab_id)
            self._persist(self._current)
            return self._current

    def _persist(self, progress: Progress) -> None:
        """Write atomically: a crash mid-write must not leave half a file."""
        if self._path is None:
            return
        scratch = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            scratch.write_text(dump(progress), encoding="utf-8")
            os.replace(scratch, self._path)
        except OSError as exc:
            _warn(f"could not write {self._path} ({exc}); progress is in memory only")

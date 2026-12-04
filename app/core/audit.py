"""Structured transcript logging.

Every prompt, completion and guardrail verdict lands here as one
JSON object per line. A later video reads this file as the defender's view, so
the shape is part of the contract: `ts`, `run_id`, `lab`, `guards`, `event`.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

_WRITE_LOCK = threading.Lock()


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True, slots=True)
class AuditLog:
    """Append-only JSONL sink. Immutable; `scoped` returns a bound copy."""

    path: Path
    run_id: str
    lab_id: str
    #: "on", "off", or "-" where it does not apply (startup, `python lab.py list`).
    guards: str
    echo: bool = False

    @classmethod
    def open(
        cls,
        path: Path,
        *,
        lab_id: str,
        guards: str,
        run_id: str | None = None,
        echo: bool = False,
    ) -> "AuditLog":
        log = cls(
            path=path,
            run_id=run_id or new_run_id(),
            lab_id=lab_id,
            guards=guards,
            echo=echo,
        )
        log._ensure_parent()
        return log

    def scoped(self, *, lab_id: str, guards: str, run_id: str | None = None) -> "AuditLog":
        return AuditLog(
            path=self.path,
            run_id=run_id or self.run_id,
            lab_id=lab_id,
            guards=guards,
            echo=self.echo,
        )

    def _ensure_parent(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            # Logging must never take the lab down, but it must never go quiet
            # either: say so on stderr and keep serving.
            print(f"[audit] cannot create {self.path.parent}: {exc}", file=sys.stderr)

    def write(self, event: str, **fields: Any) -> Mapping[str, Any]:
        record: dict[str, Any] = {
            "ts": _now(),
            "run_id": self.run_id,
            "lab": self.lab_id,
            "guards": self.guards,
            "event": event,
            **fields,
        }
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _WRITE_LOCK:
            try:
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError as exc:
                print(f"[audit] write to {self.path} failed: {exc}", file=sys.stderr)
        if self.echo:
            print(f"[audit] {line}", file=sys.stderr)
        return record


def null_log() -> AuditLog:
    """A log that writes to os.devnull. Used by tests and by `python lab.py list`."""
    return AuditLog(path=Path(os.devnull), run_id="test", lab_id="-", guards="-")

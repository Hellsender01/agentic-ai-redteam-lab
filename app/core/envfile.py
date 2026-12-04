"""Minimal .env reading and rewriting.

`lab.py` needs to read configuration and rewrite two keys on a clean clone,
before anything is installed, so this deliberately depends on nothing but the
standard library. Rewriting is immutable: `upsert` returns new text and the
caller decides whether to write it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def parse(text: str) -> dict[str, str]:
    """Read KEY=value lines. Ignores comments, blanks and `export` prefixes."""
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, _, value = line.partition("=")
        values[key.strip()] = _strip_quotes(value.strip())
    return values


def read(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    return parse(path.read_text(encoding="utf-8"))


def _render(key: str, value: str) -> str:
    needs_quotes = any(char.isspace() for char in value) or value == ""
    return f'{key}="{value}"' if needs_quotes else f"{key}={value}"


def upsert(text: str, changes: Mapping[str, str]) -> str:
    """Return `text` with `changes` applied in place, appending anything new."""
    remaining = dict(changes)
    lines = text.splitlines()
    updated: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped else ""
        if key and not stripped.startswith("#") and key in remaining:
            updated.append(_render(key, remaining.pop(key)))
        else:
            updated.append(raw)
    for key, value in remaining.items():
        updated.append(_render(key, value))
    return "\n".join(updated) + "\n"


def write_changes(path: Path, changes: Mapping[str, str]) -> dict[str, str]:
    """Apply `changes` to the file at `path`. Returns the resulting values."""
    original = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.write_text(upsert(original, changes), encoding="utf-8")
    return read(path)

#!/usr/bin/env python3
"""`tail -f`, in the standard library.

`python lab.py logs` used to shell out to `tail -f`, which Windows does not have.
Now that the entrypoint is one Python implementation, the follow has to be
Python too.

Deliberately simple: no inotify, no file-rotation handling. The lab's audit
log is append-only and lives for the length of a session, so polling is the
right amount of machinery. Stdlib only, like everything the entrypoint
touches.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Iterator

#: How far back to read before following, in bytes. The audit log's records
#: are one JSON object per line and can be long, so this is generous.
TAIL_BYTES = 16_384


def last_lines(path: Path, count: int, *, window: int = TAIL_BYTES) -> list[str]:
    """The final `count` lines, read without loading the whole file."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(max(0, size - window))
        chunk = handle.read()
    text = chunk.decode("utf-8", errors="replace")
    if size > window:
        # The first line in the window is probably a fragment; drop it.
        text = text.partition("\n")[2]
    lines = text.splitlines()
    return lines[-count:] if count else lines


def emit_line(line: str) -> None:
    """Print and flush.

    `tail -f` is line-buffered, and so must this be: Python's `print` block
    buffers whenever stdout is not a terminal, so `python lab.py logs | grep ...`
    would sit silent for 8 KB and look like a hang. Found exactly that way.
    """
    print(line, flush=True)


def follow(
    path: Path,
    *,
    count: int = 20,
    pause: float = 0.5,
    emit: Callable[[str], None] = emit_line,
    sleep: Callable[[float], None] = time.sleep,
    stop: Callable[[], bool] = lambda: False,
) -> int:
    """Print the tail of `path`, then every new line as it is appended.

    `stop` is how the tests end the loop; by default it never does, and the
    student ends it with Ctrl-C like they would end `tail -f`.
    """
    for line in last_lines(path, count):
        emit(line)
    offset = path.stat().st_size
    while not stop():
        sleep(pause)
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return 0
        if size < offset:  # truncated, e.g. by `python lab.py reset`
            offset = 0
        if size == offset:
            continue
        with path.open("rb") as handle:
            handle.seek(offset)
            fresh = handle.read()
            offset = handle.tell()
        for line in fresh.decode("utf-8", errors="replace").splitlines():
            emit(line)
    return 0


def tail_once(path: Path, count: int = 20) -> Iterator[str]:
    """The tail, without following. Used by nothing yet; kept honest by a test."""
    yield from last_lines(path, count)

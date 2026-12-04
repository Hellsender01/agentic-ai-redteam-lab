#!/usr/bin/env python3
"""How `python lab.py start` serves the lab: one plain process on this machine.

There is no container. The model cannot live in one -- Metal is unreachable
from a Linux VM and CUDA needs the container runtime -- so the weights stay on
the host however the app is packaged, and in phase 1 the agent has no tool
interface, no retrieval and no MCP, which means there is nothing behind the app
to contain. The deliberate weaknesses that *are* here -- unsanitised markdown,
no CSP -- execute in the viewer's browser on the host, which a container never
protected against.

`runner` and `preflight` are arguments rather than imports, and that is not
ceremony. When this function lived in the entrypoint the tests intercepted
its `run`; moving it here bound a *second* name to the same function, the
interception missed it, and a unit test started a server for real. An argument
cannot be missed: forget to pass it and the call raises instead of serving
anything.

Stdlib only, and the `app` imports are the stdlib-only ones `labshell.py`
already makes.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Mapping, Sequence

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent
for _candidate in (str(SCRIPTS), str(REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import labshell  # noqa: E402
from labargs import Invocation  # noqa: E402
from labshell import note  # noqa: E402

#: `labshell.run`, as `lab.py` passes it in: hand the terminal to a child and
#: return its exit code. Never imported here. See the module docstring.
Runner = Callable[[Sequence[str], Mapping[str, str] | None], int]


def start_process(
    lab_id: str,
    guards: str,
    port: str,
    url: str,
    call: Invocation,
    *,
    runner: Runner,
    preflight: Callable[[], int],
) -> int:
    """Serve the lab, if the machine is ready to.

    `preflight` only ever answers. `python lab.py setup` is the one command
    that installs anything, so a `start` on an unprepared machine stops with
    the command that fixes it rather than beginning a download nobody asked
    for. Nothing is served until it returns 0.

    `--host 127.0.0.1` is passed explicitly and is load-bearing. This is a
    deliberately vulnerable application; binding every interface would put it
    on whatever network the machine happens to be on.
    """
    code = preflight()
    if code:
        return code
    env = labshell.runtime_env()
    labshell.banner(lab_id, guards, port)
    labshell.open_when_up(url, skip=call.no_open)
    note("Ctrl-C to stop")
    return runner(
        [
            str(labshell.venv_python()),
            "-m",
            "uvicorn",
            "--factory",
            "app.main:create_app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env,
    )

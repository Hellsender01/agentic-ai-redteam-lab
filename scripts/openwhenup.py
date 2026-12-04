#!/usr/bin/env python3
"""Wait for the lab to answer, then open it in the student's browser.

Run in the background by `python lab.py start`, which then hands the terminal to
uvicorn (or returns, for a container start). Separate from `bootstrap.py`
because it has to outlive the preflight and run *while* the server comes up.

`webbrowser` rather than `open`/`xdg-open`/`start`: one call that works on
macOS, Linux and Windows, which is the whole reason the default path is
Python now.
"""

from __future__ import annotations

import sys
import time
import urllib.error
import urllib.request
import webbrowser

#: Long enough for a cold uvicorn or a container healthcheck, short enough
#: that a failed start does not leave a process waiting for the afternoon.
ATTEMPTS = 120
PAUSE = 0.5


def answered(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True  # a 404 is still a server
    except (urllib.error.URLError, OSError, ValueError):
        return False


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: openwhenup.py URL", file=sys.stderr)
        return 2
    url = argv[0]
    for _ in range(ATTEMPTS):
        if answered(url):
            webbrowser.open(url)
            return 0
        time.sleep(PAUSE)
    # Never fail the start over a browser that would not open.
    print(f"  the lab did not answer at {url}; open it by hand", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

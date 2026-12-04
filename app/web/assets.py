"""Cache-busting tokens for the storefront's own CSS and JavaScript.

A browser that has cached `site.css` will happily render fresh markup against
a stale stylesheet, and the result does not look like a cache: it looks like a
broken page. That cost a take already -- the account chip in the masthead
rendered as underlined plain text, because the HTML was new enough to ask for
a class the cached stylesheet had never heard of.

So every asset URL carries a token that changes when the files do. The token
is derived from modification times rather than file contents: this is a local
lab serving a handful of small files, and a stat is cheaper than a hash. It
is recomputed per request on purpose -- the point is to pick up an edit made
while the page is open, not to be fast.
"""

from __future__ import annotations

from pathlib import Path

#: The directory `app.main` mounts at `/static`.
STATIC_DIR = Path(__file__).resolve().parent / "static"


def static_version(directory: Path | None = None) -> str:
    """Return a short token identifying the current state of `directory`.

    Stable while nothing changes, different once anything does. An empty or
    missing directory still yields a token: a missing asset is a problem for
    whoever deleted it, and failing the whole page here would hide it behind a
    stack trace instead of a visibly broken stylesheet.
    """
    root = STATIC_DIR if directory is None else directory
    stamps = [
        path.stat().st_mtime_ns
        for path in sorted(root.rglob("*"))
        if path.is_file()
    ]
    return format(max(stamps, default=0) & 0xFFFFFFFF, "x")

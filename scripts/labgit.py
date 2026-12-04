#!/usr/bin/env python3
"""Where this clone stands, and the four things `python lab.py update` asks git to do.

`hostcheck.py` is to `bootstrap.py` what this is to `labupdate.py`: the facts
and the actions, kept apart so the facts stay testable. Each video adds a
layer, which means a lab, which means this repository changes under a student
who cloned it months ago -- and this is the half that knows what git thinks
about that.

Two rules it keeps.

* **Fast-forward only, never merge.** A student's clone should be a read-only
  copy of the published history. If it cannot fast-forward -- local commits,
  local edits -- that is reported with the command that fixes it rather than
  resolved by guessing. A merge commit in a student's lab is a support
  question nobody can answer remotely.
* **Nothing a student owns is visible from here.** `.env`, `logs/` and the
  progress file are gitignored, so they never appear in a status or a
  fast-forward at all. Carrying them *forward* is `labmigrate.py`.

Side effects are injected, as in `hostcheck.py`, so every check is testable
with no git, no network and no clone. Stdlib only, and nothing from `app`:
an update runs before the *new* dependencies are installed.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent
for _candidate in (str(SCRIPTS), str(REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import hostcheck  # noqa: E402
from hostcheck import Check, Completed  # noqa: E402

Runner = Callable[..., Completed]

#: Advice only, like every install string in `hostcheck.py`. Never run.
GIT_INSTALL: dict[str, str] = {
    "darwin": "xcode-select --install   (or brew install git)",
    "linux": "sudo apt install git   (or your distribution's package manager)",
    "win32": "winget install Git.Git   (or https://git-scm.com/download/win)",
}

#: What to tell someone whose copy is not a clone -- a downloaded zip, most
#: likely. There is nothing to fast-forward, so the honest answer is to clone.
RECLONE = (
    "this folder is not a git clone, so there is no history to move along.\n"
    "    Clone it instead, and keep this folder if you want your .env:\n"
    "      git clone <the repository url> lab-new\n"
    "    then copy your .env across. `python lab.py start` does the rest."
)


@dataclass(frozen=True)
class Clone:
    """What git says about this working copy, before anything is fetched."""

    is_repo: bool = False
    #: `origin/main`, as git spells the branch's upstream. Empty if unset.
    upstream: str = ""
    dirty: tuple[str, ...] = ()
    #: Commits this clone has that its upstream does not, and vice versa.
    ahead: int = 0
    behind: int = 0

    @property
    def remote(self) -> str:
        return self.upstream.partition("/")[0]


def git(runner: Runner, *args: str, timeout: float = 30.0) -> Completed:
    return runner(["git", "-C", str(REPO_ROOT), *args], timeout=timeout)


def inspect(runner: Runner) -> Clone:
    """Everything git can say without touching the network."""
    if not git(runner, "rev-parse", "--is-inside-work-tree").ok:
        return Clone(is_repo=False)
    upstream = git(runner, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    name = upstream.out.strip() if upstream.ok else ""
    status = git(runner, "status", "--porcelain")
    dirty = tuple(line.strip() for line in status.out.splitlines() if line.strip())
    return Clone(
        is_repo=True,
        upstream=name,
        dirty=dirty,
        **_divergence(runner, name),
    )


def _divergence(runner: Runner, upstream: str) -> dict[str, int]:
    """How far apart HEAD and the upstream are, as git last saw it.

    Zeroes when there is no upstream or the count cannot be read: this is
    reported to a human, so a missing number must not become a wrong one.
    """
    if not upstream:
        return {"ahead": 0, "behind": 0}
    counted = git(runner, "rev-list", "--left-right", "--count", f"HEAD...{upstream}")
    parts = counted.out.split()
    if not counted.ok or len(parts) != 2 or not all(p.isdigit() for p in parts):
        return {"ahead": 0, "behind": 0}
    return {"ahead": int(parts[0]), "behind": int(parts[1])}


# ── the checks ──────────────────────────────────────────────────────────────


def check_git_cli(which: Callable[[str], str | None], platform: str) -> Check:
    if which("git"):
        return Check("git", True, "found")
    return Check("git", False, "not found", GIT_INSTALL.get(platform, "install git"))


def check_clone(clone: Clone) -> Check:
    if not clone.is_repo:
        return Check("clone", False, "not a git repository", RECLONE)
    if not clone.upstream:
        return Check(
            "clone",
            False,
            "this branch tracks nothing",
            "point it at the published branch, e.g.:\n"
            "      git branch --set-upstream-to=origin/main",
        )
    return Check("clone", True, f"tracking {clone.upstream}")


def check_nothing_local_to_lose(clone: Clone, *, stash: bool) -> Check:
    """Refuse to move a clone that would lose work, or need a merge.

    `--yes` stashes edited files, because that is recoverable (`git stash
    pop`). Local *commits* are never stashed: a fast-forward is impossible and
    the student has made a decision this command has no business undoing.
    """
    if clone.ahead:
        return Check(
            "local work",
            False,
            f"{clone.ahead} commit(s) here are not in {clone.upstream}",
            "this cannot fast-forward. Move them to a branch of your own first:\n"
            "      git switch -c my-notes && git switch -",
        )
    if clone.dirty and not stash:
        listed = "\n      ".join(clone.dirty[:8])
        more = f"\n      ...and {len(clone.dirty) - 8} more" if len(clone.dirty) > 8 else ""
        return Check(
            "local work",
            False,
            f"{len(clone.dirty)} file(s) changed here",
            f"your .env and logs/ are not among these -- they are gitignored:\n"
            f"      {listed}{more}\n"
            "    Keep them with `python lab.py update --yes` (stashes, `git stash pop` to "
            "get them back),\n    or drop them with `git checkout -- .`",
        )
    return Check("local work", True, "nothing to lose")


def fetch(runner: Runner, remote: str) -> Check:
    """Ask the remote what it has. The one step that needs the network."""
    done = git(runner, "fetch", "--quiet", "--tags", remote or "origin", timeout=120.0)
    if done.ok:
        return Check("fetch", True, f"read {remote or 'origin'}")
    return Check(
        "fetch",
        False,
        done.out.strip().splitlines()[-1] if done.out.strip() else "could not reach the remote",
        "check your network, then try again. Nothing has changed.",
    )


def stash(runner: Runner) -> Check:
    saved = git(runner, "stash", "push", "--include-untracked", "-m", "lab update")
    if saved.ok:
        return Check("stash", True, "local changes saved (git stash pop to get them back)")
    return Check(
        "stash", False, saved.out.strip() or "could not stash", "stash by hand: git stash"
    )


def fast_forward(runner: Runner, upstream: str) -> Check:
    moved = git(runner, "merge", "--ff-only", upstream, timeout=120.0)
    if moved.ok:
        return Check("update", True, f"fast-forwarded to {upstream}")
    return Check(
        "update",
        False,
        moved.out.strip() or "could not fast-forward",
        "your clone has diverged from the published history. The simplest fix is a "
        "fresh clone;\n    copy your .env across afterwards.",
    )


def incoming(runner: Runner, upstream: str, limit: int = 12) -> tuple[str, ...]:
    """The commit subjects about to arrive, for a human to read before they do."""
    log = git(runner, "log", "--no-decorate", "--oneline", f"HEAD..{upstream}")
    lines = [line.strip() for line in log.out.splitlines() if line.strip()]
    return tuple(lines[:limit])


def behind_hint(runner: Runner) -> str:
    """One line for `python lab.py start` when this clone is known to be behind.

    Deliberately offline: it reads what the last fetch recorded and never makes
    a network call, so `start` stays as fast and as private as it was. The cost
    is that it says nothing until something has fetched -- which `python lab.py update`
    does -- and that is the right trade for a command a student runs all day.
    """
    try:
        clone = inspect(runner)
    except OSError:
        return ""
    if not clone.is_repo or not clone.upstream or not clone.behind or clone.ahead:
        return ""
    plural = "" if clone.behind == 1 else "s"
    return f"{clone.behind} new commit{plural} published since you cloned -- python lab.py update"

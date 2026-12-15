#!/usr/bin/env python3
"""The flow `python lab.py update` runs: move an old clone to the latest video's lab.

`labgit.py` says where the clone stands and `labmigrate.py` carries the
student's own things across; this is the order those happen in, which is the
only part with a design decision left in it.

**Every refusal happens before anything is written.** A student who cannot
update is left exactly where they were rather than halfway: git has not moved,
`.env` is untouched, nothing has been re-installed. That is why the checks run
to completion in sequence and why `fetch` -- which changes nothing locally --
comes before the questions about local work.

**Then the order reverses: git moves first, and everything else answers to
it.** `.env` is migrated against the *new* `.env.example`, and the
dependencies are installed from the *new* `requirements.txt`, because both are
answers to a question only the new version can ask.

**A failed prepare is the command's failure.** A clone that has moved but
cannot serve is the one state worse than a clone that never moved, so it
reports loudly rather than printing a cheerful summary over the top of it.

Side effects are injected exactly as in `bootstrap.py`, so the whole thing --
up to date, behind, dirty, no git, no remote, offline, a new lab arriving --
can be driven with no git and no network.
"""

from __future__ import annotations

import importlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent
for _candidate in (str(SCRIPTS), str(REPO_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

import hostcheck  # noqa: E402
import labgit  # noqa: E402
import labhandoff  # noqa: E402
import labmigrate  # noqa: E402
from hostcheck import Check, Completed, Report  # noqa: E402

Runner = Callable[..., Completed]
Reader = Callable[[Path], dict[str, str]]
Writer = Callable[[Path, Mapping[str, str]], object]
Exists = Callable[[Path], bool]


@dataclass(frozen=True)
class Outcome:
    """What an update did, as a value the caller reports rather than prints."""

    report: Report = field(default_factory=lambda: Report(()))
    #: True once the clone has actually fast-forwarded.
    moved: bool = False
    #: True when there was nothing to do, which is a success, not a no-op bug.
    already_current: bool = False
    #: True when `--check` stopped before applying anything.
    previewed: bool = False
    upstream: str = ""
    behind: int = 0
    incoming: tuple[str, ...] = ()
    stashed: bool = False
    added_env: tuple[str, ...] = ()
    strays: tuple[str, ...] = ()
    labs_before: tuple[str, ...] = ()
    labs_after: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.report.ok

    @property
    def new_labs(self) -> tuple[str, ...]:
        return labmigrate.new_labs(self.labs_before, self.labs_after)


def update(
    *,
    reader: Reader,
    writer: Writer,
    prepare: Callable[[], int],
    exists: Exists = Path.is_file,
    repo: Path = REPO_ROOT,
    scripts: Path = SCRIPTS,
    runner: Runner = hostcheck.run,
    which: Callable[[str], str | None] = hostcheck.default_which,
    platform: str = sys.platform,
    python: str = sys.executable,
    venv_python: Callable[[], str] = lambda: sys.executable,
    check_only: bool = False,
    stash_allowed: bool = False,
) -> Outcome:
    """Every step in order, stopping at the first a student has to act on."""
    checks: list[Check] = [labgit.check_git_cli(which, platform)]
    if not checks[-1].ok:
        return Outcome(report=Report(tuple(checks)))

    clone = labgit.inspect(runner)
    checks.append(labgit.check_clone(clone))
    if not checks[-1].ok:
        return Outcome(report=Report(tuple(checks)))

    checks.append(labgit.fetch(runner, clone.remote))
    if not checks[-1].ok:
        return Outcome(report=Report(tuple(checks)), upstream=clone.upstream)

    # Re-read: the fetch is what makes `behind` mean anything at all.
    clone = labgit.inspect(runner)
    base = {"report": Report(tuple(checks)), "upstream": clone.upstream, "behind": clone.behind}
    if not clone.behind:
        return Outcome(**base, already_current=True)

    waiting = labgit.incoming(runner, clone.upstream)
    if check_only:
        return Outcome(**base, previewed=True, incoming=waiting)

    # From here on a refusal still reports what is waiting: a student told
    # only "you have local changes" has no idea what they are holding up.
    pending = {**base, "incoming": waiting}

    checks.append(labgit.check_nothing_local_to_lose(clone, stash=stash_allowed))
    if not checks[-1].ok:
        return Outcome(**{**pending, "report": Report(tuple(checks))})

    stashed = False
    if clone.dirty:
        checks.append(labgit.stash(runner))
        if not checks[-1].ok:
            return Outcome(**{**pending, "report": Report(tuple(checks))})
        stashed = True

    labctl = scripts / "labctl.py"
    before = labmigrate.lab_ids(runner, python, labctl)
    checks.append(labgit.fast_forward(runner, clone.upstream))
    if not checks[-1].ok:
        return Outcome(**{**pending, "report": Report(tuple(checks)), "stashed": stashed})

    env_path, example_path = repo / ".env", repo / ".env.example"
    handed = labhandoff.post_pull(runner, python, repo)
    if handed is not None:
        migrated, added = handed
    else:
        _reloaded_migration()
        migrated, added = labmigrate.migrate_env(
            env_path, example_path, reader=reader, writer=writer, exists=exists
        )
    checks.append(migrated)
    strays = labmigrate.env_strays(reader(example_path), reader(env_path))

    settled = {
        "moved": True,
        "upstream": clone.upstream,
        "behind": clone.behind,
        "incoming": waiting,
        "stashed": stashed,
        "added_env": added,
        "strays": strays,
        "labs_before": before,
    }
    if not migrated.ok:
        return Outcome(report=Report(tuple(checks)), **settled)

    checks.append(_prepared(prepare))
    after = labmigrate.lab_ids(runner, venv_python(), labctl)
    return Outcome(report=Report(tuple(checks)), **settled, labs_after=after)


def _reloaded_migration() -> None:
    """Re-read `labmigrate` from the tree the fast-forward has just written.

    **The fallback** for when `labhandoff.post_pull` could not get an answer
    out of a child. It is strictly weaker: a reload fixes the migration's
    rules but still runs them inside a process that imported everything else
    before the pull. The child is the real answer; this is what keeps a clone
    that cannot spawn one no worse off than it was.

    **An update runs the code it is updating.** Without this, `migrate_env`
    below is the OLD version's, so a key the new version wants *generated*
    rather than copied gets the example's default -- and for a default that is
    deliberately empty, `.env` gains a key with no value and the app refuses
    to start at its own config boundary. That is the one failure an additive
    migration exists to prevent, and it shipped: see the 2026-12-16
    checkpoint. `lab_ids` already crosses this seam in a child process for the
    same reason and says so; the migration beside it did not.

    Best effort, and loud when it fails: the clone is already fast-forwarded,
    so finishing with the old rules beats dying on a half-updated tree -- but
    the student is told which rules ran, because a silent fallback here is a
    `.env` nobody suspects.
    """
    try:
        importlib.reload(labmigrate)
    except Exception as exc:  # noqa: BLE001 - any import failure means "keep the old one"
        print(
            "  warning: could not re-read scripts/labmigrate.py after the pull "
            f"({exc}); .env was migrated with the previous version's rules. "
            "If the lab will not start, run: python lab.py setup",
            file=sys.stderr,
        )


def _prepared(prepare: Callable[[], int]) -> Check:
    """Re-install what the new version needs. Its failure is the command's."""
    if prepare() == 0:
        return Check("prepare", True, "dependencies and models are ready")
    return Check(
        "prepare",
        False,
        "the lab is updated but is not ready to run",
        "fix what the preparation step printed above, then: python lab.py start",
    )


def lines_for(outcome: Outcome) -> tuple[str, ...]:
    """What to tell a student, in the order they want to read it.

    Separate from `update` so that the sentences are testable without running
    a flow, and so that a flow cannot accidentally report something it did not
    do: everything here is read off the `Outcome`.
    """
    if outcome.already_current:
        return (f"already on the latest lab ({outcome.upstream})",)
    if not outcome.behind:
        # A git check failed before anything was compared. The checks and the
        # remedy are the whole message; "0 new commits on :" is noise.
        return ()

    plural = "" if outcome.behind == 1 else "s"
    lines = [f"{outcome.behind} new commit{plural} on {outcome.upstream}:"]
    lines += [f"  {line}" for line in outcome.incoming]
    if outcome.previewed:
        lines.append("run python lab.py update to apply this. Nothing has changed.")
        return tuple(lines)
    if not outcome.moved:
        return tuple(lines)

    # Only claim a lab is new when there was a listing to compare against. An
    # unreadable "before" makes every lab look new, and saying so on screen
    # would be worse than saying nothing.
    if outcome.labs_before and outcome.new_labs:
        joined = ", ".join(outcome.new_labs)
        lines.append(f"new in this version: {joined}  (python lab.py list to read them)")
    elif outcome.labs_after:
        lines.append(f"labs: {', '.join(outcome.labs_after)}")
    for key in outcome.added_env:
        lines.append(f".env gained {key}; its default is in .env.example if you want to change it")
    if outcome.strays:
        joined = ", ".join(outcome.strays)
        lines.append(f"your .env has settings this version no longer uses: {joined}")
    lines.append("your .env, your logs and your solved challenges were kept")
    if outcome.stashed:
        lines.append("your local changes are in the stash: git stash pop")
    if outcome.ok:
        lines.append("restart the lab to serve the new version: python lab.py start")
    return tuple(lines)


def render(outcome: Outcome, *, note: Callable[[str], None]) -> int:
    """Print the checks, then the sentences, then the remedy if one is owed."""
    for check in outcome.report.checks:
        note(f"{check.name:12} {'ok' if check.ok else 'FAILED':7} {check.detail}")
    if outcome.report.checks:
        note("")
    for line in lines_for(outcome):
        note(line)
    if outcome.ok:
        return 0
    print("", file=sys.stderr)
    print(outcome.report.render(), file=sys.stderr)
    return 1


def behind_hint(runner: Runner = hostcheck.run) -> str:
    """Re-exported so `lab.py` has one import for the whole feature."""
    return labgit.behind_hint(runner)

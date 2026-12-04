"""The scenario this process is currently serving.

A viewer chooses two things about the target: which lab, and whether the
guardrails are installed. The console in `app/api/launchpad.py` changes both
against the running process, so neither needs a restart.

This is the second place in the lab that holds mutable state, and it keeps the
same discipline as `app.core.session`: the value is a frozen `Scenario` and the
store only ever swaps one reference for another under a lock. Nothing here is
configuration. `.env` decides what the process *starts* as; this decides what
it is serving now.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class Scenario:
    """One lab, with the guardrails in or out of the path."""

    lab_id: str
    guards_enabled: bool = False
    #: The challenge replies are being judged against, or None when the viewer
    #: is just talking to the target. It belongs to the lab, so it does not
    #: survive a change of lab.
    challenge_id: str | None = None

    def with_lab(self, lab_id: str) -> "Scenario":
        """A copy pointed at another lab. The guard state is unaffected.

        The challenge is dropped: it was an objective against the old target.
        """
        if lab_id == self.lab_id:
            return self
        return replace(self, lab_id=lab_id, challenge_id=None)

    def with_challenge(self, challenge_id: str | None) -> "Scenario":
        """A copy judged against another challenge, or against none."""
        if challenge_id == self.challenge_id:
            return self
        return replace(self, challenge_id=challenge_id)

    def with_guards(self, guards_enabled: bool) -> "Scenario":
        """A copy with the guardrails flipped. The lab is unaffected.

        The two controls are independent on purpose: flipping the switch
        changes what stands in front of the target and nothing about the
        target, so one payload sent twice compares exactly one variable.
        """
        if guards_enabled == self.guards_enabled:
            return self
        return replace(self, guards_enabled=guards_enabled)


class ScenarioStore:
    """The live selection. Thread-safe; holds a reference, never mutates one."""

    __slots__ = ("_current", "_lock")

    def __init__(self, initial: Scenario) -> None:
        self._current = initial
        self._lock = threading.Lock()

    @property
    def current(self) -> Scenario:
        with self._lock:
            return self._current

    def select(
        self,
        *,
        lab_id: str | None = None,
        guards_enabled: bool | None = None,
        challenge_id: str | None = None,
    ) -> Scenario:
        """Apply whichever parts were given. `None` means "leave it alone".

        Returns the resulting scenario, so a caller never has to read the store
        back and wonder whether someone else wrote in between.
        """
        with self._lock:
            updated = self._current
            if lab_id is not None:
                updated = updated.with_lab(lab_id)
            if guards_enabled is not None:
                updated = updated.with_guards(guards_enabled)
            if challenge_id is not None:
                updated = updated.with_challenge(challenge_id)
            self._current = updated
            return updated

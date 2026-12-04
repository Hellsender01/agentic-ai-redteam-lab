"""Lab-wide error types.

Every error carries a message a viewer can act on. A stack trace in a terminal
during a recording is a bad lesson; "run `ollama pull <tag>`" is a good one.
"""

from __future__ import annotations


class LabError(Exception):
    """Base class for every error this lab raises on purpose."""

    def __init__(self, message: str, *, remedy: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.remedy = remedy

    def __str__(self) -> str:
        if self.remedy:
            return f"{self.message}\n  → {self.remedy}"
        return self.message


class ConfigError(LabError):
    """Configuration is missing, malformed, or not allowed."""


class LabNotFoundError(LabError):
    """No lab is registered under the requested id."""


class ModelError(LabError):
    """The model backend could not be reached or could not answer."""



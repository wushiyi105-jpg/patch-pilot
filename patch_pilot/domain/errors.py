"""Small domain error vocabulary shared by the app, adapters, and web layer."""

from __future__ import annotations


class PatchPilotError(Exception):
    """Base error with a message safe to show to the local user."""


class ValidationError(PatchPilotError):
    """The user's input or an imported workspace does not meet the product contract."""


class NotFound(PatchPilotError):
    """A case or task does not exist."""


class Conflict(PatchPilotError):
    """The action cannot run because the object changed or is in the wrong state."""


class ModelFailure(PatchPilotError):
    """The model endpoint failed or returned an unusable response."""

    def __init__(self, message: str, *, category: str = "model_error") -> None:
        super().__init__(message)
        self.category = category


class ConfigurationChanged(ModelFailure):
    """The saved key or endpoint changed after the user confirmed the task."""

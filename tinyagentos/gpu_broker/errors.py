"""Engine error base, kept import-light so the worker link can subclass it."""
from __future__ import annotations


class EngineError(RuntimeError):
    """An engine call failed or was refused; ``status`` is the HTTP status if any."""

    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status

"""The end of a call to a provider that has a path of its own."""
from __future__ import annotations

from typing import Any

from tinyagentos.activity.feed import ANSWER, note
from tinyagentos.activity.models import PREFIX
from tinyagentos.llm_gateway.forward import Route, _notify_lifecycle


def _answered(state: Any, principal: str, route: Route, *, answered: bool = True) -> None:
    """A provider with a path of its own is through with a call.

    ``answered``: a model's answer came, so the activity feed is told."""
    if answered:
        note(state, ANSWER, principal, PREFIX + route.model_name, route.backend_name)
    _notify_lifecycle(state, route.backend_name)

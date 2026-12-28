"""The end of a call to a provider that has a path of its own."""
from __future__ import annotations

from typing import Any

from tinyagentos.activity.feed import ANSWER, note
from tinyagentos.activity.models import PREFIX
from tinyagentos.llm_gateway.forward import Route, _notify_lifecycle


def _note_answer(state: Any, principal: str, route: Route) -> None:
    """A model's answer came: the activity feed is told."""
    note(state, ANSWER, principal, PREFIX + route.model_name, route.backend_name, route="gateway")


def _lifecycle_notice(state: Any, route: Route) -> None:
    """A provider with a path of its own is through with a call."""
    _notify_lifecycle(state, route.backend_name)

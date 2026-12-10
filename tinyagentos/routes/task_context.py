"""Shared task-history context helper (tsk-jn37rt round-4 split).

``_event_context`` builds the denormalised caller context recorded on every
task-history event. It lives here (a leaf module) so BOTH ``routes/projects.py``
(the 10 mutation routes that pass it to the store) and ``routes/task_history.py``
(the read/revert/search routes) can import it without an import cycle.
"""
from __future__ import annotations

import uuid

from fastapi import Request


def _event_context(request: Request, *, reason: str | None = None) -> dict:
    """The denormalised caller context for a task-history event (tsk-jn37rt).

    Records HOW the mutation reached the controller: ``via`` (the auth path
    the middleware set: session, agent_token, device_bearer, registry_jwt,
    local_token, ...), ``origin_host`` (the request's Host header) and
    ``trace_id`` (the incoming ``X-Request-Id`` when one is present, else a
    freshly minted id so every event carries a correlation handle). An agent
    caller also gets its bound ``agent_name`` when the middleware recorded one.

    ``reason`` is an optional free-text note the route passes (e.g. a close
    reason). Empty fields are omitted so the stored context stays small.
    """
    ctx: dict = {}
    via = getattr(request.state, "via", None)
    if via:
        ctx["via"] = str(via)
    host = request.headers.get("host")
    if host:
        ctx["origin_host"] = str(host)
    trace = request.headers.get("x-request-id")
    if trace:
        ctx["trace_id"] = str(trace)
    else:
        ctx["trace_id"] = uuid.uuid4().hex
    agent_name = getattr(request.state, "agent_name", None)
    if agent_name:
        ctx["agent_name"] = str(agent_name)
    if reason:
        ctx["reason"] = str(reason)
    return ctx


def _mutation_history(
    request: Request, is_agent: bool, *, reason: str | None = None
) -> dict:
    """The (actor_kind, context) kwargs every task-mutation store call passes
    (tsk-jn37rt): the actor's kind for the event and the denormalised caller
    context. One helper keeps each mutation route's history plumbing to a
    single line (``**_mutation_history(request, is_agent)``)."""
    return {
        "actor_kind": "agent" if is_agent else "human",
        "context": _event_context(request, reason=reason),
    }

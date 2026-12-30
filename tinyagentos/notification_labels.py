"""Human-readable names for ids that appear in notification text.

A notification is often the only surface a decision is made from, so its text
must name things the way the reader knows them: the project's name, the agent's
registered handle, the user's name, the task's title. These helpers resolve an
id to that name and fall back to the id itself when no name exists (or a
lookup fails), so building a notification can never fail on a lookup.

Because that text names things, it must not be a broadcast (every user reads a
broadcast row). ``admin_user_ids`` and ``project_audience`` name the users a
named notification is addressed to instead (tsk-g7w4yu).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


async def project_label(app_state: Any, project_id: Optional[str]) -> str:
    """The project's name, or *project_id* when it has none or cannot be read."""
    if not project_id:
        return ""
    store = getattr(app_state, "project_store", None)
    if store is not None:
        try:
            project = await store.get_project(project_id)
        except Exception:
            project = None
        name = (project or {}).get("name")
        if name:
            return name
    return project_id


async def actor_label(app_state: Any, actor_id: Optional[str]) -> str:
    """The display name of an agent canonical id or a user id.

    Agents are looked up first (registered handle, then display name), then
    users (full name, then username). An id that resolves to neither, or a free
    text actor such as ``"user"``, is returned unchanged.
    """
    if not actor_id:
        return actor_id or ""
    registry = getattr(app_state, "agent_registry", None)
    if registry is not None:
        try:
            record = await registry.get(actor_id)
        except Exception:
            record = None
        if record:
            name = record.get("handle") or record.get("display_name")
            if name:
                return name
    auth = getattr(app_state, "auth", None)
    if auth is not None:
        try:
            # Reads the account file, so not on the event loop.
            user = await asyncio.to_thread(auth.get_user_by_id, actor_id)
        except Exception:
            user = None
        if user:
            name = user.get("full_name") or user.get("username")
            if name:
                return name
    return actor_id


async def with_asker_names(decision: Optional[dict], app_state: Any) -> Optional[dict]:
    """Return *decision* with a human-readable name beside every actor id.

    A decision names its asker (``from_agent``) and, once withdrawn, its
    withdrawer (``withdrawn_by``); both are stored as ids (an agent canonical id
    or a user id). A reader knows people and agents by name, not by id, so each
    id gets a ``<field>_name`` beside it, resolved like ``from_name``: the
    agent's registered handle first, then the user's display name, falling back
    to the id itself when no name exists (so rendering can never fail on a
    lookup). A field that is empty gets no ``_name`` (an absent withdrawer is
    not named). Returns the decision unchanged when *decision* is None.
    """
    if not decision:
        return decision
    return (await with_asker_names_all([decision], app_state))[0]


async def with_asker_names_all(decisions: list[dict], app_state: Any) -> list[dict]:
    """``with_asker_names`` for a whole list; every id is looked up once."""
    names: dict[str, str] = {}
    return [await _named(d, app_state, names) for d in decisions]


async def _named(decision: dict, app_state: Any, names: dict[str, str]) -> dict:
    out = dict(decision)
    for field in ("from_agent", "withdrawn_by"):
        actor_id = (out.get(field) or "").strip()
        if actor_id:
            if actor_id not in names:
                names[actor_id] = await actor_label(app_state, actor_id)
            out[f"{field}_name"] = names[actor_id]
    return out


def task_label(task: Optional[dict], task_id: str) -> str:
    """The task's title in quotes, or *task_id* when the task has no title."""
    title = (task or {}).get("title")
    return f'"{title}"' if title else task_id


def admin_user_ids(app_state: Any) -> list[str]:
    """Ids of every admin user, or an empty list when users cannot be read."""
    auth = getattr(app_state, "auth", None)
    if auth is None:
        return []
    try:
        users = auth.list_users()
    except Exception:
        # No broadcast fallback: that would leak the named text to every user.
        logger.warning("could not list users to address admin notifications", exc_info=True)
        return []
    return [u["id"] for u in users if u.get("is_admin") and u.get("id")]


async def project_audience(app_state: Any, project_id: Optional[str]) -> list[str]:
    """Ids of the users who may see *project_id*: its owner, then every admin."""
    ids: list[str] = []
    store = getattr(app_state, "project_store", None)
    if project_id and store is not None:
        try:
            project = await store.get_project(project_id)
        except Exception:
            project = None
        owner = (project or {}).get("user_id")
        if owner:
            ids.append(owner)
    for admin_id in admin_user_ids(app_state):
        if admin_id not in ids:
            ids.append(admin_id)
    return ids

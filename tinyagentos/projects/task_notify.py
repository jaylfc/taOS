"""User notifications for project task lifecycle events (tsk-76z7rt).

The store layer owns this notification path (lead ruling 17641/17646). When an
agent claims or closes a project task, the project's audience (owner + admins)
gets one bell row each, and the configured webhooks get one post for the event.

The design is shaped by four rulings:

* **Only claimed and closed notify.** ``task.created``/``released``/``reopened``/
  ``updated`` write nothing (17629: "no flood"). Their sources are not in
  ``NotificationStore.EVENT_TYPES`` anyway, so a per-person mute could not key
  on them.
* **A bell row only when an agent did it.** What the owner does by hand must
  never notify the owner (17629 item 1). An actor is an agent iff the registry
  holds it; a hand actor gets the webhook but no row.
* **One webhook per event, for every actor.** The webhook posts once through
  ``NotificationStore.post_webhook`` BEFORE any row is written, so a muted first
  recipient can no longer swallow it (the fault of today, 17646). Rows are
  written with ``webhook=False``.
* **No flood of bell rows either.** Several claimed/closed events on one project
  within :data:`GROUP_WINDOW` seconds collapse into one entry per person
  ("3 tasks closed in <project>"), updated in place. The open group is held in
  the caller's in-memory ``groups`` dict: **on a restart it is gone, and the
  next event opens a fresh row** (17641 item 4 asks this to be named in the
  code, which this paragraph does).

Best-effort throughout: the mutation has already committed, so a notification
failure must never turn a successful mutation into an error.
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Iterator

from tinyagentos.notification_updates import update_in_place

if TYPE_CHECKING:
    from tinyagentos.notifications import NotificationStore

logger = logging.getLogger(__name__)

# The two sources that notify. Both are in NotificationStore.EVENT_TYPES, so the
# per-person mute works as it is and no new pref key is needed (17641 item 1).
_NOTIFIABLE = {"task.claimed": "claimed", "task.closed": "closed"}

# Several events on one project within this window collapse into one entry.
GROUP_WINDOW = 60.0

_quiet: ContextVar[bool] = ContextVar("task_notify_quiet", default=False)


@contextmanager
def quiet() -> Iterator[None]:
    """No notices and no webhooks for changes made inside the block.

    For a sync that copies many old changes at once: linking a repository with a
    thousand closed issues must not send a thousand webhooks.
    """
    token = _quiet.set(True)
    try:
        yield
    finally:
        _quiet.reset(token)


async def notify_task_event(
    notif: "NotificationStore | None",
    *,
    kind: str,
    payload: dict,
    project_id: str,
    title: str,
    label_state: Any,
    groups: dict,
) -> None:
    """Notify the project's audience about a claimed/closed task. Best-effort.

    ``label_state`` carries ``project_store``/``agent_registry``/``auth`` and
    optionally ``config`` so the audience and the actor's name resolve the way
    every other named notification resolves them (``notification_labels``).
    ``groups`` is the caller's in-memory open-group map, keyed
    ``(project_id, source)``; it lives and dies with the caller, so a restart
    simply starts fresh. ``title`` is the task's title from the row the caller
    already loaded; the event frame carries no body (S2 privacy spec).
    """
    if notif is None or _quiet.get():
        return
    verb = _NOTIFIABLE.get(kind)
    if verb is None:
        return
    try:
        actor_id = str(payload.get("claimed_by") or payload.get("closed_by") or "")
        actor_name = await _actor_name(label_state, actor_id)
        project_name = await _project_name(label_state, project_id)
        message = _event_message(verb, actor_name, title, project_name)

        # One webhook per event, for EVERY actor (a hand actor included), posted
        # before any row so a muted first recipient cannot swallow it (17646).
        await notif.post_webhook(f"Task {verb}", message, "info")

        # A bell row only when an agent did it (17629 item 1). A configured
        # agent name is resolved to its canonical registry id through trusted
        # config only (never by handle or by user name).
        is_agent, canonical_actor = await _resolve_agent_actor(label_state, actor_id)
        if not is_agent:
            return
        audience = await _audience(label_state, project_id)
        if not audience:
            return
        task_id = str(payload.get("id") or "")
        data = {
            "kind": kind,
            "task_id": task_id,
            "project_id": project_id,
            # A typed target so a press on the entry can open the task
            # (17629 item 3); the desktop route registry is purely additive.
            "target": {"kind": "project_task", "project_id": project_id, "task_id": task_id},
        }
        await _open_or_group(
            notif,
            groups=groups,
            key=(project_id, kind),
            audience=audience,
            verb=verb,
            project_name=project_name,
            source=kind,
            message=message,
            data=data,
        )
    except Exception:  # noqa: BLE001 - a notification failure must not break the mutation
        logger.warning("task notification failed for %s", kind, exc_info=True)


def _event_message(verb: str, actor_name: str, title: str, project_name: str) -> str:
    """The person-facing text: names the agent, the task and the project."""
    quoted = f"'{title}'" if title else "a task"
    who = actor_name or "someone"
    where = f" on {project_name}" if project_name else ""
    return f"{who} {verb} {quoted}{where}"


def _group_message(count: int, verb: str, project_name: str) -> str:
    """The collapsed text for several events on one project in the window."""
    where = f" in {project_name}" if project_name else ""
    return f"{count} tasks {verb}{where}"


async def _actor_name(label_state: Any, actor_id: str) -> str:
    """The actor's registered name, never the bare id (17629 item 3)."""
    if not actor_id:
        return ""
    try:
        from tinyagentos.notification_labels import actor_label

        return await actor_label(label_state, actor_id)
    except Exception:
        return actor_id


async def _project_name(label_state: Any, project_id: str) -> str:
    try:
        from tinyagentos.notification_labels import project_label

        return await project_label(label_state, project_id)
    except Exception:
        return project_id


async def _audience(label_state: Any, project_id: str) -> list[str]:
    """Owner + admins, one row each, never a broadcast (17641 item 2)."""
    try:
        from tinyagentos.notification_labels import project_audience

        return await project_audience(label_state, project_id)
    except Exception:
        return []


def _resolve_agent_canonical_id(label_state: Any, actor_id: str) -> str | None:
    """Resolve a configured agent name to its canonical registry id.

    Only the trusted agent configuration is consulted (configured ``name`` to
    ``registry_canonical_id``). Handles and user names are never matched.
    """
    config = getattr(label_state, "config", None)
    if config is None or not actor_id:
        return None
    try:
        agents = getattr(config, "agents", None) or []
    except Exception:
        return None
    for agent in agents:
        try:
            if agent.get("name") == actor_id:
                cid = agent.get("registry_canonical_id")
                if cid:
                    return str(cid)
        except Exception:
            continue
    return None


async def _resolve_agent_actor(label_state: Any, actor_id: str) -> tuple[bool, str]:
    """Return (is_agent, canonical_or_original_id).

    Accepts a canonical registry id (HTTP path) or a configured agent name that
    maps to a canonical id through trusted config (chat-command path).
    """
    if not actor_id:
        return False, actor_id
    registry = getattr(label_state, "agent_registry", None)
    if registry is None:
        return False, actor_id
    try:
        if (await registry.get(actor_id)) is not None:
            return True, actor_id
    except Exception:
        pass
    canonical = _resolve_agent_canonical_id(label_state, actor_id)
    if canonical:
        try:
            if (await registry.get(canonical)) is not None:
                return True, canonical
        except Exception:
            return False, actor_id
    return False, actor_id


async def _write_row(notif: "NotificationStore", rows: dict, user_id: str, verb: str, source: str, message: str, data: dict) -> None:
    """One new row for one person. A failure here must not skip the others."""
    try:
        row_id = await notif.add(
            title=f"Task {verb}",
            message=message,
            level="info",
            source=source,
            data=data,
            user_id=user_id,
            webhook=False,  # the webhook already posted once (17646)
        )
    except Exception:
        logger.warning("task notification to %s failed", user_id, exc_info=True)
        return
    if row_id is not None:
        rows[user_id] = row_id


async def _open_or_group(
    notif: "NotificationStore | None",
    *,
    groups: dict,
    key: tuple,
    audience: list[str],
    verb: str,
    project_name: str,
    source: str,
    message: str,
    data: dict,
) -> None:
    """Write one row per person, or fold this event into the open group.

    A group opened less than :data:`GROUP_WINDOW` seconds ago is updated in
    place (one row per person, message becomes "N tasks <verb> in <project>");
    otherwise a fresh group opens. One failed recipient neither fails the change
    nor skips the others (17641 item 2). Events of one group wait for each other,
    and who gets the entry, and who has muted it, is asked for every event.
    """
    async with groups.setdefault((*key, "lock"), asyncio.Lock()):
        now = time.time()
        group = groups.get(key)
        if group is None or now - group["started"] >= GROUP_WINDOW:
            group = groups[key] = {"started": now, "task_ids": set(), "rows": {}, "rev": 0}
        group["task_ids"].add(data.get("task_id"))
        group["rev"] += 1  # tells the desktop and linked controllers: new again
        count = len(group["task_ids"])  # the same task twice is still one task
        text = message if count == 1 else _group_message(count, verb, project_name)
        row_data = {**data, "rev": group["rev"]}
        for user_id in audience:
            row_id = group["rows"].get(user_id)
            if row_id is not None and await _update_row(notif, row_id, user_id, source, text, row_data):
                continue
            await _write_row(notif, group["rows"], user_id, verb, source, text, row_data)


async def _update_row(notif: "NotificationStore", row_id: int, user_id: str, source: str, message: str, data: dict) -> bool:
    """Count up the open entry of one person. False: it is gone, write a new one."""
    try:
        if (await notif._get_event_pref(user_id, source)).get("muted"):
            return True  # muted since: the entry stays as it is
        return await update_in_place(notif, row_id, message, data)
    except Exception:
        logger.warning("grouped task row update failed for %s", row_id, exc_info=True)
        return True

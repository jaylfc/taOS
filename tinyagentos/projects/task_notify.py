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

import json
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Iterator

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

    ``label_state`` carries ``project_store``/``agent_registry``/``auth`` so the
    audience and the actor's name resolve the way every other named
    notification resolves them (``notification_labels``). ``groups`` is the
    caller's in-memory open-group map, keyed ``(project_id, source)``; it lives
    and dies with the caller, so a restart simply starts fresh. ``title`` is the
    task's title from the row the caller already loaded; the event frame carries
    no body (S2 privacy spec).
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

        # A bell row only when an agent did it (17629 item 1).
        if not actor_id or not await _is_agent(label_state, actor_id):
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


async def _is_agent(label_state: Any, actor_id: str) -> bool:
    """An actor is an agent iff the registry holds it (17629 item 1)."""
    registry = getattr(label_state, "agent_registry", None)
    if registry is None or not actor_id:
        return False
    try:
        return (await registry.get(actor_id)) is not None
    except Exception:
        return False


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
    nor skips the others (17641 item 2).
    """
    now = time.time()
    group = groups.get(key)
    if group is not None and now - group["started"] < GROUP_WINDOW:
        group["task_ids"].add(data.get("task_id"))
        count = len(group["task_ids"])  # the same task twice is still one task
        text = message if count == 1 else _group_message(count, verb, project_name)
        for row_id in list(group["rows"].values()):
            await _update_row(notif, row_id, text, data)
        return

    rows: dict[str, int] = {}
    for user_id in audience:
        try:
            row_id = await notif.add(
                title=f"Task {verb}",
                message=message,
                level="info",
                source=source,
                data=data,
                user_id=user_id,
                webhook=False,  # the webhook already posted once above (17646).
            )
        except Exception:
            # One failed write must not skip the remaining recipients.
            logger.warning("task notification to %s failed", user_id, exc_info=True)
            continue
        if row_id is not None:
            rows[user_id] = row_id
    groups[key] = {
        "started": now,
        "task_ids": {data.get("task_id")},
        "rows": rows,
    }


async def _update_row(notif: "NotificationStore | None", row_id: int, message: str, data: dict) -> None:
    """Update one grouped row in place and make it unread again: it tells of
    something the person has not seen yet. No new row, no webhook (the event's
    webhook already posted once). Reaches the store's own connection the way the
    repo's cross-module readers do (memory_index, chat/fork); best-effort."""
    db = getattr(notif, "_db", None)
    if db is None:
        return
    try:
        await db.execute(
            "UPDATE notifications SET message = ?, data = ?, timestamp = ?, read = 0 WHERE id = ?",
            (message, json.dumps(data), int(time.time()), row_id),
        )
        await db.commit()
    except Exception:
        logger.warning("grouped task row update failed for %s", row_id, exc_info=True)

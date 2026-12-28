"""The read-only task list a small device shows.

Only tasks of the person's own projects, the rule a signed-in non-admin
already has, and only the listed fields: no body, comments, files or people.
"""
from __future__ import annotations

import json
import re
import time

DONE_FOR_S = 24 * 3600
PAGE = 50
_TITLE = 120
_NAME = 120
_CURSOR = re.compile(r"(\d{1,12}(?:\.\d{1,12})?):([A-Za-z0-9_-]{1,64})")

# Cancelled tasks are none of the five states a device knows, so they are left out.
_PAGE_SQL = """
SELECT id, project_id, title, status, assignee_id, claimed_by, updated_at
FROM project_tasks
WHERE project_id IN (SELECT value FROM json_each(?))
  AND (status IN ('open', 'claimed', 'parked', 'quarantined')
       OR (status = 'closed' AND COALESCE(closed_at, updated_at) >= ?))
  {after}
ORDER BY updated_at DESC, id DESC
LIMIT ?
"""

# The two ways a task is blocked, as the ready_tasks view reads them. A blocker
# in another project blocks too, but its title is not shown.
_BLOCKERS_SQL = """
SELECT t.id, CASE WHEN bt.project_id = t.project_id THEN bt.title END
FROM project_tasks t
JOIN task_relationships r ON r.from_task_id = t.id AND r.kind = 'blocks'
JOIN project_tasks bt ON bt.id = r.to_task_id
WHERE t.id IN (SELECT value FROM json_each(?1))
  AND bt.status NOT IN ('closed', 'cancelled')
UNION ALL
SELECT t.id, bt.title
FROM project_tasks t
-- CROSS JOIN keeps this order, so each blocker is one look-up by its id and not
-- a walk through the whole project. 'blocked-on:' is eleven characters.
CROSS JOIN json_each(CASE WHEN json_valid(t.labels) THEN t.labels ELSE '[]' END) je
CROSS JOIN project_tasks bt
  ON je.value GLOB 'blocked-on:*' AND bt.id = substr(je.value, 12)
  AND bt.project_id = t.project_id
WHERE t.id IN (SELECT value FROM json_each(?1))
  AND bt.status NOT IN ('closed', 'cancelled')
"""


class BadCursor(ValueError):
    pass


def parse_cursor(text: str) -> tuple[float, str]:
    match = _CURSOR.fullmatch(text)
    if match is None:
        raise BadCursor(text)
    return float(match.group(1)), match.group(2)


async def _rows(store, sql: str, params: tuple) -> list:
    async with store._read(sql, params) as cur:
        return list(await cur.fetchall())


async def _agent_name(state, actor: str) -> str | None:
    """A name only for something known to be an agent; never a raw id."""
    record = await state.agent_registry.get(actor)  # holds agents only
    if record is not None:
        return record.get("display_name") or record.get("handle") or None
    names = {a.get("name") for a in (state.config.agents or []) if isinstance(a, dict)}
    return actor if actor in names else None


async def list_device_tasks(state, user_id: str, after: tuple[float, str] | None = None) -> dict:
    now = time.time()
    projects = {p["id"]: p["name"] for p in await state.project_store.list_for_user(user_id)}
    store = state.project_task_store
    page: list = []
    if projects:
        params: list = [json.dumps(list(projects)), now - DONE_FOR_S]
        where = ""
        if after is not None:
            where = "AND (updated_at < ? OR (updated_at = ? AND id < ?))"
            params += [after[0], after[0], after[1]]
        page = await _rows(store, _PAGE_SQL.format(after=where), (*params, PAGE + 1))
    truncated = len(page) > PAGE
    page = page[:PAGE]

    open_ids = [r[0] for r in page if r[3] == "open"]
    blockers: dict[str, str | None] = {}
    if open_ids:
        for task_id, title in await _rows(store, _BLOCKERS_SQL, (json.dumps(open_ids),)):
            blockers[task_id] = blockers.get(task_id) or title

    names: dict[str, str | None] = {}
    tasks = []
    for task_id, project_id, title, status, assignee, claimer, updated_at in page:
        why = None
        if status == "closed":
            shown = "done"
        elif status == "claimed":
            shown = "doing"
        elif status in ("parked", "quarantined"):
            shown, why = "blocked", status
        elif task_id in blockers:
            shown, why = "blocked", blockers[task_id]
        else:
            shown = "todo"
        actor = claimer or assignee
        agent = None
        if actor and actor != user_id:
            if actor not in names:
                names[actor] = await _agent_name(state, actor)
            agent = names[actor]
        tasks.append({
            "id": task_id, "title": title[:_TITLE], "project_id": project_id,
            "project_name": projects[project_id][:_NAME], "state": shown,
            "agent": agent[:_NAME] if agent else None,
            "mine": actor == user_id and shown != "done",
            "updated_at": int(updated_at),
            "blocked_by": why[:_TITLE] if why else None,
        })
    last = page[-1] if truncated else None
    return {
        "tasks": tasks,
        "server_time": int(now),
        "truncated": truncated,
        "next": f"{float(last[6])!r}:{last[0]}" if last else None,
    }

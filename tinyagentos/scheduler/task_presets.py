"""Default-preset seeding and applying for scheduled routines (tsk-phzxwl repair 6).

An existing install keeps the old preset rows, and those name commands nobody
can run (qmd embed, a curl health check). On open they are REPLACED by the
runnable defaults, but only while the stored tasks are exactly the old default:
a preset the person edited stays exactly as they left it. "Exactly the old
default" is a comparison of the stored task list, so an edit of any kind (a
different command, schedule, name, or description) keeps the row.

Applying a preset also skips the tasks that cannot run and says so, instead of
creating rows nobody can run.
"""
from __future__ import annotations

import json
import logging

logger = logging.getLogger(__name__)

# The old default presets exactly as origin/dev seeded them: commands nobody can
# run. Used ONLY to decide whether a stored preset is still the old default.
OLD_DEFAULT_PRESETS: dict[str, list[dict]] = {
    "Daily Memory Maintenance": [
        {"name": "Daily Embed", "schedule": "0 2 * * *", "command": "qmd embed",
         "description": "Embed new content at 2am"},
        {"name": "Memory Cleanup", "schedule": "0 3 * * *",
         "command": "qmd maintenance --cleanup", "description": "Clean orphaned vectors at 3am"},
    ],
    "Health Checks": [
        {"name": "Backend Ping", "schedule": "*/5 * * * *",
         "command": "curl -sf http://localhost:7833/health",
         "description": "Check rkllama every 5 min"},
    ],
}


def _normalise(tasks: list[dict]) -> list[tuple]:
    """A comparable form of a task list: order-insensitive, key-insensitive."""
    return sorted(
        (t.get("name", ""), t.get("schedule", ""), t.get("command", ""), t.get("description", ""))
        for t in tasks
    )


async def seed_presets(db, defaults: list[dict]) -> None:
    """Seed *defaults*, replacing a stored row only while it is the old default.

    A preset whose name is one of the OLD_DEFAULT_PRESETS and whose stored tasks
    are exactly that old default is replaced: by the new runnable default when
    there is one, or removed when there is not (the old "Health Checks" curl
    preset has no runnable replacement, and leaving it would keep offering rows
    nobody can run). A preset the person edited (any difference) stays exactly
    as they left it. A brand-new name is added; a custom name is never touched.
    """
    new_by_name = {p["name"]: p for p in defaults}
    for name, old_default in OLD_DEFAULT_PRESETS.items():
        cursor = await db.execute("SELECT tasks FROM task_presets WHERE name = ?", (name,))
        row = await cursor.fetchone()
        if row is None:
            continue
        stored = json.loads(row[0])
        if _normalise(stored) != _normalise(old_default):
            continue  # edited by the person: it stays, exactly as they left it
        replacement = new_by_name.get(name)
        if replacement is None:
            await db.execute("DELETE FROM task_presets WHERE name = ?", (name,))
        else:
            await db.execute(
                "UPDATE task_presets SET description = ?, tasks = ? WHERE name = ?",
                (replacement.get("description", ""),
                 json.dumps(replacement["tasks"]), name),
            )
    for name, preset in new_by_name.items():
        cursor = await db.execute(
            "SELECT 1 FROM task_presets WHERE name = ?", (name,)
        )
        if await cursor.fetchone() is None:
            await db.execute(
                "INSERT INTO task_presets (name, description, tasks) VALUES (?, ?, ?)",
                (name, preset.get("description", ""), json.dumps(preset["tasks"])),
            )


async def apply_preset(store, preset_id: int, agent_name: str, timezone: str = "") -> dict:
    """Apply a preset to one agent, skipping the tasks that cannot run.

    The times of the preset count in *timezone* (IANA name, empty: UTC).

    Applying it twice changes nothing the second time: a task that already
    exists for that agent (same name, schedule and command) is skipped, and the
    answer says so. A task whose command nobody can run is skipped and counted
    in skipped_cannot_run, so the answer never claims a row was created that
    cannot run.
    """
    from tinyagentos.scheduler.routine_actions import is_dispatchable

    async with store._db.execute(
        "SELECT tasks FROM task_presets WHERE id = ?", (preset_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if not row:
        return {"preset_found": False, "tasks_created": 0, "skipped": 0,
                "skipped_cannot_run": 0, "already_applied": False}
    tasks = json.loads(row[0])
    existing = {
        (t["name"], t["schedule"], t["command"])
        for t in await store.list_tasks(agent_name=agent_name)
    }
    created = 0
    skipped = 0
    skipped_cannot_run = 0
    for task in tasks:
        command = task.get("command", "")
        if not is_dispatchable(command):
            skipped_cannot_run += 1
            continue
        key = (task["name"], task["schedule"], command)
        if key in existing:
            skipped += 1
            continue
        await store.add_task(
            task["name"], task["schedule"], command,
            agent_name, task.get("description", ""), timezone,
        )
        created += 1
    return {
        "preset_found": True, "tasks_created": created, "skipped": skipped,
        "skipped_cannot_run": skipped_cannot_run,
        "already_applied": created == 0 and skipped > 0,
    }

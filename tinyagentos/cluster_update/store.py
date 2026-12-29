"""The saved plan: one row per plan, one row per device in it.

At most one plan is active. The database enforces it (a unique index over the
active ones), because a lock in memory cannot see a second process. Every step
change names the state it expects, so a change that comes too late does nothing.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid

from tinyagentos.base_store import BaseStore

RUNNING, PAUSED, WAITING_PLAN, DONE_PLAN, STOPPED = "running", "paused", "waiting", "done", "stopped"
ACTIVE = (RUNNING, PAUSED, WAITING_PLAN)

WAITING = "waiting"
FINISHING = "finishing its work"
UPDATING = "updating"
CHECKING = "checking"
DONE = "done"
OFF = "waits until it is on"
PERSON = "waits for a person"
FAILED = "failed"
LEFT_OUT = "left out"
IN_HAND = (FINISHING, UPDATING, CHECKING)
#: Picked up again by themselves once the device can be updated.
OPEN = (WAITING, OFF, PERSON)

_PLAN_JSON = ("detail",)
_STEP_COLUMNS = frozenset({
    "state", "reason", "went_back", "attempt", "from_commit", "running",
    "started_at", "since", "done_at", "detail"})
_PLAN_COLUMNS = frozenset({"status", "reason", "runner", "stopping", "alive_at", "finished_at", "detail"})


class ClusterUpdateStore(BaseStore):
    AUTOCOMMIT = True
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS update_plans (
        id            TEXT PRIMARY KEY,
        scope         TEXT NOT NULL,
        status        TEXT NOT NULL,
        reason        TEXT NOT NULL DEFAULT '',
        target        TEXT NOT NULL,
        branch        TEXT NOT NULL DEFAULT '',
        taosmd_target TEXT,
        started_by    TEXT NOT NULL DEFAULT '',
        controller_id TEXT,
        machine       TEXT,
        runner        TEXT NOT NULL DEFAULT '',
        stopping      INTEGER NOT NULL DEFAULT 0,
        created_at    REAL NOT NULL,
        alive_at      REAL NOT NULL,
        finished_at   REAL,
        detail        TEXT NOT NULL DEFAULT '{}'
    );
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_update_plan
        ON update_plans ((1)) WHERE status IN ('running', 'paused', 'waiting');
    CREATE TABLE IF NOT EXISTS update_plan_steps (
        plan_id     TEXT NOT NULL,
        pos         INTEGER NOT NULL,
        device_id   TEXT NOT NULL,
        kind        TEXT NOT NULL,
        name        TEXT NOT NULL,
        part_of     TEXT,
        state       TEXT NOT NULL,
        reason      TEXT NOT NULL DEFAULT '',
        went_back   INTEGER,
        attempt     INTEGER NOT NULL DEFAULT 1,
        from_commit TEXT,
        running     TEXT,
        started_at  REAL,
        since       REAL NOT NULL,
        done_at     REAL,
        detail      TEXT NOT NULL DEFAULT '{}',
        PRIMARY KEY (plan_id, device_id)
    );
    """

    async def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        async with self._db.execute(sql, args) as cur:
            names = [c[0] for c in cur.description]
            rows = [dict(zip(names, r)) for r in await cur.fetchall()]
        for row in rows:
            if "detail" in row:
                row["detail"] = json.loads(row["detail"])
        return rows

    async def _with_steps(self, plans: list[dict]) -> dict | None:
        if not plans:
            return None
        plan = plans[0]
        plan["steps"] = await self._rows(
            "SELECT * FROM update_plan_steps WHERE plan_id = ? ORDER BY pos", (plan["id"],))
        return plan

    async def active(self) -> dict | None:
        return await self._with_steps(await self._rows(
            "SELECT * FROM update_plans WHERE status IN ('running', 'paused', 'waiting')"))

    async def latest(self) -> dict | None:
        """The active plan, else the one that ended last."""
        return await self.active() or await self._with_steps(await self._rows(
            "SELECT * FROM update_plans ORDER BY created_at DESC, rowid DESC LIMIT 1"))

    async def get(self, plan_id: str) -> dict | None:
        return await self._with_steps(await self._rows("SELECT * FROM update_plans WHERE id = ?", (plan_id,)))

    async def create(self, plan: dict, steps: list[dict], *, now: float | None = None) -> tuple[dict, bool]:
        """Save a new plan, or give back the active one. ``(plan, was it made)``.

        A plan that only waits for devices that are off makes room for one with
        another target: that one brings those devices the newer version.
        """
        at = time.time() if now is None else now
        plan_id = uuid.uuid4().hex

        async def work():
            active = await self._rows(
                "SELECT id, status, target, taosmd_target FROM update_plans"
                " WHERE status IN ('running', 'paused', 'waiting')")
            if active:
                old = active[0]
                same = (old["target"], old["taosmd_target"]) == (plan["target"], plan.get("taosmd_target"))
                if old["status"] != WAITING_PLAN or same:
                    return old["id"], False
                await self._db.execute(
                    "UPDATE update_plans SET status = 'stopped', finished_at = ?, reason = ? WHERE id = ?",
                    (at, "A newer update took its place.", old["id"]))
            await self._db.execute(
                "INSERT INTO update_plans (id, scope, status, target, branch, taosmd_target, started_by,"
                " controller_id, machine, runner, created_at, alive_at, detail)"
                " VALUES (?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (plan_id, plan["scope"], plan["target"], plan.get("branch", ""), plan.get("taosmd_target"),
                 plan.get("started_by", ""), plan.get("controller_id"), plan.get("machine"),
                 plan.get("runner", ""), at, at, json.dumps(plan.get("detail") or {})))
            for pos, step in enumerate(steps):
                await self._db.execute(
                    "INSERT INTO update_plan_steps (plan_id, pos, device_id, kind, name, part_of, state,"
                    " from_commit, running, since) VALUES (?, ?, ?, ?, ?, ?, 'waiting', ?, ?, ?)",
                    (plan_id, pos, step["device_id"], step["kind"], step["name"], step.get("part_of"),
                     step.get("running"), step.get("running"), at))
            return plan_id, True

        try:
            found, made = await self._immediate_write(work, what="cluster update: new plan")
        except sqlite3.IntegrityError:   # another process was first: its plan is the plan
            existing = await self.active()
            if existing is None:
                raise
            return existing, False
        return await self.get(found), made

    async def plan_now(self, plan_id: str) -> dict | None:
        """The plan's own row if it has not ended (read inside a transaction)."""
        rows = await self._rows("SELECT * FROM update_plans WHERE id = ?"
                                " AND status IN ('running', 'paused', 'waiting')", (plan_id,))
        return rows[0] if rows else None

    async def _put(self, table: str, allowed: frozenset, values: dict, where: str, args: tuple) -> bool:
        """The bare UPDATE; the caller holds the transaction."""
        unknown = set(values) - allowed
        if unknown:
            raise ValueError(f"not a column of {table}: {sorted(unknown)}")
        values = {k: json.dumps(v) if k == "detail" else v for k, v in values.items()}
        async with self._db.execute(
                f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in values)} WHERE {where}",
                (*values.values(), *args)) as cur:
            return cur.rowcount > 0

    async def put_plan(self, plan_id: str, values: dict) -> bool:
        return await self._put("update_plans", _PLAN_COLUMNS, values,
                               "id = ? AND status IN ('running', 'paused', 'waiting')", (plan_id,))

    async def put_step(self, step: dict, values: dict) -> bool:
        """Change *step* if it is still in the state and attempt the caller saw."""
        return await self._put(
            "update_plan_steps", _STEP_COLUMNS, values,
            "plan_id = ? AND device_id = ? AND state = ? AND attempt = ? AND EXISTS (SELECT 1 FROM update_plans"
            " WHERE id = plan_id AND status IN ('running', 'paused', 'waiting'))",
            (step["plan_id"], step["device_id"], step["state"], step["attempt"]))

    async def set_plan(self, plan_id: str, **values) -> bool:
        return await self._immediate_write(lambda: self.put_plan(plan_id, values), what="cluster update: plan")

    async def claim(self, plan_id: str, before: str, runner: str) -> bool:
        """This process takes the plan over from the one that had it. Once."""
        return await self._immediate_write(lambda: self._put(
            "update_plans", _PLAN_COLUMNS, {"runner": runner},
            "id = ? AND runner = ? AND status IN ('running', 'paused', 'waiting')", (plan_id, before)),
            what="cluster update: take over")

    async def set_step(self, step: dict, **values) -> bool:
        return await self._immediate_write(lambda: self.put_step(step, values), what="cluster update: step")

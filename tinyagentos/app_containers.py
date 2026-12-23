from __future__ import annotations

import asyncio

import json
import secrets
import time

from tinyagentos.base_store import BaseStore

_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"

RUNTIMES = ("lxc", "docker")
SHARING = ("shareable", "own", "suite-only")
#: "takeover": a container made by hand, put under taOS by a signed-in admin.
CREATED_BY = ("install", "suite", "user", "takeover")
_COLS = ("id", "name", "runtime", "node", "backend_ref", "base_image", "limits_json", "sharing",
         "ports_json", "origin_port", "moving", "created_by", "created_at", "updated_at",
         "project", "instance_uuid", "owner_id", "collector_off", "pairing_fp", "purpose",
         "suspended", "uid", "gid", "order_serial")
_SELECT = f"SELECT {', '.join(_COLS)} FROM app_containers"

APP_CONTAINERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS app_containers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    runtime TEXT NOT NULL,
    node TEXT NOT NULL DEFAULT 'local',
    backend_ref TEXT NOT NULL,
    base_image TEXT NOT NULL DEFAULT '',
    limits_json TEXT NOT NULL DEFAULT '{}',
    sharing TEXT NOT NULL DEFAULT 'shareable',
    ports_json TEXT NOT NULL DEFAULT '{}',
    origin_port INTEGER NOT NULL DEFAULT 0,
    moving INTEGER NOT NULL DEFAULT 0,
    created_by TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    project TEXT NOT NULL DEFAULT '',
    instance_uuid TEXT NOT NULL DEFAULT '',
    owner_id TEXT NOT NULL DEFAULT '',
    collector_off INTEGER NOT NULL DEFAULT 0,
    pairing_fp TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT 'list',
    suspended TEXT NOT NULL DEFAULT '',
    uid INTEGER NOT NULL DEFAULT 1000,
    gid INTEGER NOT NULL DEFAULT 1000,
    order_serial INTEGER NOT NULL DEFAULT 0
);
"""


def _as_dict(row) -> dict:
    d = dict(zip(_COLS, row))
    for column, name in (("limits_json", "limits"), ("ports_json", "ports")):
        try:
            value = json.loads(d.pop(column) or "{}")
        except ValueError:
            value = {}
        d[name] = value if isinstance(value, dict) else {}
    ports = {}
    for key, port in d["ports"].items():
        try:
            ports[str(key)] = int(port)
        except (TypeError, ValueError):
            pass
    d["ports"] = ports
    d["moving"], d["collector_off"] = bool(d["moving"]), bool(d["collector_off"])
    for name in ("origin_port", "created_at", "updated_at"):
        d[name] = int(d[name])
    return d


def _new_id() -> str:
    suffix = "".join(secrets.choice(_ALPHABET) for _ in range(6))
    return f"ac-{suffix}"


class AppContainersStore(BaseStore):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Held while a name's record is looked up and written.
        self.record_lock = asyncio.Lock()
    SCHEMA = APP_CONTAINERS_SCHEMA

    async def _post_init(self) -> None:
        cur = await self._db.execute("PRAGMA table_info(app_containers)")
        have = {row[1] for row in await cur.fetchall()}
        # Written out in full: the schema-column guard reads literal statements only.
        for column, statement in (
            ("project",
             "ALTER TABLE app_containers ADD COLUMN project "
             "TEXT NOT NULL DEFAULT ''"),
            ("instance_uuid",
             "ALTER TABLE app_containers ADD COLUMN instance_uuid "
             "TEXT NOT NULL DEFAULT ''"),
            ("owner_id",
             "ALTER TABLE app_containers ADD COLUMN owner_id "
             "TEXT NOT NULL DEFAULT ''"),
            ("collector_off",
             "ALTER TABLE app_containers ADD COLUMN collector_off "
             "INTEGER NOT NULL DEFAULT 0"),
            ("pairing_fp",
             "ALTER TABLE app_containers ADD COLUMN pairing_fp "
             "TEXT NOT NULL DEFAULT ''"),
            ("purpose",
             "ALTER TABLE app_containers ADD COLUMN purpose "
             "TEXT NOT NULL DEFAULT 'list'"),
            ("suspended",
             "ALTER TABLE app_containers ADD COLUMN suspended "
             "TEXT NOT NULL DEFAULT ''"),
            ("uid",
             "ALTER TABLE app_containers ADD COLUMN uid "
             "INTEGER NOT NULL DEFAULT 1000"),
            ("gid",
             "ALTER TABLE app_containers ADD COLUMN gid "
             "INTEGER NOT NULL DEFAULT 1000"),
            ("order_serial",
             "ALTER TABLE app_containers ADD COLUMN order_serial "
             "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in have:
                await self._db.execute(statement)

    async def create(
        self,
        *,
        name: str,
        runtime: str,
        node: str = "local",
        base_image: str = "",
        limits: dict | None = None,
        sharing: str = "shareable",
        created_by: str = "install",
        backend_ref: str | None = None,
        project: str = "",
        instance_uuid: str = "",
        owner_id: str = "",
        pairing_fp: str = "",
        uid: int = 1000,
        gid: int = 1000,
    ) -> dict:
        if runtime not in RUNTIMES:
            raise ValueError("invalid runtime")
        if sharing not in SHARING:
            raise ValueError("invalid sharing")
        if created_by not in CREATED_BY:
            raise ValueError("invalid created_by")
        if not name:
            raise ValueError("name is empty")

        for _ in range(8):
            cid = _new_id()
            async with self._db.execute(
                "SELECT 1 FROM app_containers WHERE id = ?", (cid,)
            ) as cur:
                if await cur.fetchone() is None:
                    break
        else:
            raise RuntimeError("could not allocate app container id")

        if backend_ref is None:
            backend_ref = f"taos-{cid}"
        now = int(time.time())
        limits_json = json.dumps(limits or {})

        await self._db.execute(
            """INSERT INTO app_containers
               (id, name, runtime, node, backend_ref, base_image, limits_json, sharing, ports_json, origin_port, moving, created_by, created_at, updated_at, project, instance_uuid, owner_id, pairing_fp, uid, gid)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, '{}', 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                cid,
                name,
                runtime,
                node,
                backend_ref,
                base_image,
                limits_json,
                sharing,
                created_by,
                now,
                now,
                project,
                instance_uuid,
                owner_id,
                pairing_fp,
                uid,
                gid,
            ),
        )
        await self._db.commit()
        result = await self.get(cid)
        if result is None:
            raise RuntimeError("failed to create app container")
        return result

    async def get(self, container_id: str) -> dict | None:
        async with self._db.execute(f"{_SELECT} WHERE id = ?", (container_id,)) as cur:
            row = await cur.fetchone()
        return None if row is None else _as_dict(row)

    async def list(self, node: str | None = None, runtime: str | None = None) -> list[dict]:
        sql = _SELECT
        params: list = []
        clauses: list[str] = []
        if node is not None:
            clauses.append("node = ?")
            params.append(node)
        if runtime is not None:
            clauses.append("runtime = ?")
            params.append(runtime)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at ASC, id ASC"
        async with self._db.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [_as_dict(row) for row in rows]

    async def pin_uuid(self, container_id: str, instance_uuid: str) -> bool:
        """Note the instance on first sight. False when it is another one."""
        await self._db.execute(
            "UPDATE app_containers SET instance_uuid = ? WHERE id = ? AND instance_uuid = ''",
            (instance_uuid, container_id))
        await self._db.commit()
        record = await self.get(container_id)
        return record is not None and record["instance_uuid"] == instance_uuid

    async def set_collector_off(self, container_id: str, off: bool) -> None:
        await self._db.execute(
            "UPDATE app_containers SET collector_off = ?, updated_at = ? WHERE id = ?",
            (int(off), int(time.time()), container_id))
        await self._db.commit()

    async def suspend(self, container_id: str, reason: str) -> None:
        await self._db.execute(
            "UPDATE app_containers SET suspended = ? WHERE id = ?", (reason, container_id))
        await self._db.commit()

    async def resume(self, container_id: str, pairing_fp: str) -> None:
        # Continuing after another instance showed up adopts that one.
        await self._db.execute(
            "UPDATE app_containers SET instance_uuid = CASE WHEN suspended = '' "
            "THEN instance_uuid ELSE '' END, suspended = '', pairing_fp = ? WHERE id = ?",
            (pairing_fp, container_id))
        await self._db.commit()

    async def claim(self, container_id: str, owner_id: str, pairing_fp: str, *,
                    uid: int | None, gid: int | None, instance_uuid: str) -> None:
        """A record nobody owns, taken over by an admin, with what they gave.
        What they left out stays as recorded."""
        await self._db.execute(
            "UPDATE app_containers SET owner_id = ?, pairing_fp = ?, created_by = 'takeover', "
            "uid = COALESCE(?, uid), gid = COALESCE(?, gid), instance_uuid = COALESCE(NULLIF(?, ''), instance_uuid), "
            "suspended = '' WHERE id = ? AND owner_id = ''",
            (owner_id, pairing_fp, uid, gid, instance_uuid, container_id))
        await self._db.commit()

    async def next_serial(self, container_id: str) -> int:
        async with self._db.execute(
            "UPDATE app_containers SET order_serial = MAX(order_serial + 1, ?) WHERE id = ? "
            "RETURNING order_serial", (int(time.time()), container_id)) as cur:
            row = await cur.fetchone()
        await self._db.commit()
        return row[0] if row else None

    async def set_node(self, container_id: str, node: str) -> dict | None:
        now = int(time.time())
        await self._db.execute(
            "UPDATE app_containers SET node = ?, updated_at = ? WHERE id = ?",
            (node, now, container_id),
        )
        await self._db.commit()
        return await self.get(container_id)

    async def set_port(self, container_id: str, internal_port: int, host_port: int) -> dict | None:
        existing = await self.get(container_id)
        if existing is None:
            return None
        ports = dict(existing.get("ports") or {})
        ports[str(internal_port)] = int(host_port)
        now = int(time.time())
        await self._db.execute(
            "UPDATE app_containers SET ports_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(ports), now, container_id),
        )
        await self._db.commit()
        return await self.get(container_id)

    async def set_origin_port(self, container_id: str, port: int) -> dict | None:
        now = int(time.time())
        await self._db.execute(
            "UPDATE app_containers SET origin_port = ?, updated_at = ? WHERE id = ?",
            (int(port), now, container_id),
        )
        await self._db.commit()
        return await self.get(container_id)

    async def try_lease(self, container_id: str) -> bool:
        now = int(time.time())
        cur = await self._db.execute(
            "UPDATE app_containers SET moving = 1, updated_at = ? WHERE id = ? AND moving = 0",
            (now, container_id),
        )
        await self._db.commit()
        return cur.rowcount == 1

    async def release_lease(self, container_id: str) -> None:
        now = int(time.time())
        await self._db.execute(
            "UPDATE app_containers SET moving = 0, updated_at = ? WHERE id = ?",
            (now, container_id),
        )
        await self._db.commit()

    async def delete(self, container_id: str) -> bool:
        row = await self.get(container_id)
        if row is None:
            return False
        await self._db.execute("DELETE FROM app_containers WHERE id = ?", (container_id,))
        await self._db.commit()
        return True

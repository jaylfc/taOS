"""Persistent store for model settings.

Backed by a single SQLite database (``model_settings.db`` in the data dir) so
settings survive restarts and are shared by the HTTP API, the taosctl CLI and
the gateway. Every write is accompanied by an audit event.

The store itself performs NO authorization: callers (routes, CLI) enforce who
may touch which scope. The store opens lazily on first use so tests that build
their own app do not need to wire the lifespan.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from tinyagentos.atomic_io import apply_wal_pragmas


class ModelSettingsStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._db: sqlite3.Connection | None = None

    # ------------------------------------------------------------------ init
    async def _ensure_init(self) -> None:
        if self._db is not None:
            return
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        apply_wal_pragmas(conn)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS agent_settings (
                agent_name TEXT NOT NULL,
                setting    TEXT NOT NULL,
                value      TEXT NOT NULL,
                mode       TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (agent_name, setting)
            );
            CREATE TABLE IF NOT EXISTS channel_settings (
                channel_id TEXT NOT NULL,
                setting    TEXT NOT NULL,
                value      TEXT NOT NULL,
                mode       TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (channel_id, setting)
            );
            CREATE TABLE IF NOT EXISTS model_defaults (
                model    TEXT NOT NULL,
                setting  TEXT NOT NULL,
                value    TEXT NOT NULL,
                mode     TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (model, setting)
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                kind       TEXT NOT NULL,
                actor      TEXT NOT NULL,
                agent      TEXT,
                channel    TEXT,
                model      TEXT,
                setting    TEXT,
                value      TEXT,
                mode       TEXT,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_audit_agent ON audit_events(agent, created_at);
            CREATE INDEX IF NOT EXISTS idx_audit_channel ON audit_events(channel, created_at);
            """
        )
        conn.commit()
        self._db = conn

    async def init(self) -> None:
        await self._ensure_init()

    async def close(self) -> None:
        db = self._db
        self._db = None
        if db is not None:
            try:
                db.close()
            except sqlite3.Error:  # pragma: no cover - best effort
                pass

    # ---------------------------------------------------------------- agents
    async def set_agent_setting(
        self, agent_name: str, setting: str, value: Any, mode: str, actor: str
    ) -> None:
        await self._ensure_init()
        assert self._db is not None
        self._db.execute(
            "INSERT INTO agent_settings (agent_name, setting, value, mode, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(agent_name, setting) DO UPDATE SET value=excluded.value, "
            "mode=excluded.mode, updated_at=excluded.updated_at",
            (agent_name, setting, json.dumps(value), mode, time.time()),
        )
        self._db.commit()
        await self._audit("set", actor, agent=agent_name, setting=setting, value=value, mode=mode)

    async def delete_agent_setting(self, agent_name: str, setting: str | None, actor: str) -> None:
        await self._ensure_init()
        assert self._db is not None
        if setting is None:
            self._db.execute(
                "DELETE FROM agent_settings WHERE agent_name = ?", (agent_name,)
            )
            self._db.commit()
            await self._audit("reset_all", actor, agent=agent_name)
        else:
            cur = self._db.execute(
                "DELETE FROM agent_settings WHERE agent_name = ? AND setting = ?",
                (agent_name, setting),
            )
            self._db.commit()
            if cur.rowcount:
                await self._audit("reset", actor, agent=agent_name, setting=setting)

    async def list_agent_settings(self, agent_name: str) -> list[dict]:
        await self._ensure_init()
        assert self._db is not None
        rows = self._db.execute(
            "SELECT setting, value, mode, updated_at FROM agent_settings "
            "WHERE agent_name = ? ORDER BY setting",
            (agent_name,),
        ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    # ------------------------------------------------------------- channels
    async def set_channel_setting(
        self, channel_id: str, setting: str, value: Any, mode: str, actor: str
    ) -> None:
        await self._ensure_init()
        assert self._db is not None
        self._db.execute(
            "INSERT INTO channel_settings (channel_id, setting, value, mode, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(channel_id, setting) DO UPDATE SET value=excluded.value, "
            "mode=excluded.mode, updated_at=excluded.updated_at",
            (channel_id, setting, json.dumps(value), mode, time.time()),
        )
        self._db.commit()
        await self._audit("set", actor, channel=channel_id, setting=setting, value=value, mode=mode)

    async def delete_channel_setting(self, channel_id: str, setting: str | None, actor: str) -> None:
        await self._ensure_init()
        assert self._db is not None
        if setting is None:
            self._db.execute(
                "DELETE FROM channel_settings WHERE channel_id = ?", (channel_id,)
            )
            self._db.commit()
            await self._audit("reset_all", actor, channel=channel_id)
        else:
            cur = self._db.execute(
                "DELETE FROM channel_settings WHERE channel_id = ? AND setting = ?",
                (channel_id, setting),
            )
            self._db.commit()
            if cur.rowcount:
                await self._audit("reset", actor, channel=channel_id, setting=setting)

    async def list_channel_settings(self, channel_id: str) -> list[dict]:
        await self._ensure_init()
        assert self._db is not None
        rows = self._db.execute(
            "SELECT setting, value, mode, updated_at FROM channel_settings "
            "WHERE channel_id = ? ORDER BY setting",
            (channel_id,),
        ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    # ----------------------------------------------------------- model defaults
    async def set_model_default(
        self, model: str, setting: str, value: Any, mode: str, actor: str
    ) -> None:
        await self._ensure_init()
        assert self._db is not None
        self._db.execute(
            "INSERT INTO model_defaults (model, setting, value, mode, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(model, setting) DO UPDATE SET value=excluded.value, "
            "mode=excluded.mode, updated_at=excluded.updated_at",
            (model, setting, json.dumps(value), mode, time.time()),
        )
        self._db.commit()
        await self._audit("set", actor, model=model, setting=setting, value=value, mode=mode)

    async def delete_model_default(self, model: str, setting: str | None, actor: str) -> None:
        await self._ensure_init()
        assert self._db is not None
        if setting is None:
            self._db.execute("DELETE FROM model_defaults WHERE model = ?", (model,))
            self._db.commit()
            await self._audit("reset_all", actor, model=model)
        else:
            cur = self._db.execute(
                "DELETE FROM model_defaults WHERE model = ? AND setting = ?", (model, setting)
            )
            self._db.commit()
            if cur.rowcount:
                await self._audit("reset", actor, model=model, setting=setting)

    async def list_model_defaults(self, model: str) -> list[dict]:
        await self._ensure_init()
        assert self._db is not None
        rows = self._db.execute(
            "SELECT setting, value, mode, updated_at FROM model_defaults "
            "WHERE model = ? ORDER BY setting",
            (model,),
        ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    # ---------------------------------------------------------------- audit
    async def audit_events(
        self, *, agent: str | None = None, channel: str | None = None, limit: int | None = None
    ) -> list[dict]:
        await self._ensure_init()
        assert self._db is not None
        where: list[str] = []
        params: list[Any] = []
        if agent is not None:
            where.append("agent = ?")
            params.append(agent)
        if channel is not None:
            where.append("channel = ?")
            params.append(channel)
        sql = "SELECT id, kind, actor, agent, channel, model, setting, value, mode, created_at FROM audit_events"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self._db.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    async def _audit(
        self,
        kind: str,
        actor: str,
        *,
        agent: str | None = None,
        channel: str | None = None,
        model: str | None = None,
        setting: str | None = None,
        value: Any = None,
        mode: str | None = None,
    ) -> None:
        assert self._db is not None
        self._db.execute(
            "INSERT INTO audit_events (kind, actor, agent, channel, model, setting, value, mode, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, actor, agent, channel, model, setting,
             json.dumps(value) if value is not None else None, mode, time.time()),
        )
        self._db.commit()

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> dict:
        return {
            "setting": row["setting"],
            "value": json.loads(row["value"]) if row["value"] is not None else None,
            "mode": row["mode"],
            "updated_at": row["updated_at"],
        }

from __future__ import annotations

import json
import time
from typing import Any

from tinyagentos.base_store import BaseStore


class ClusterRedundancyStore(BaseStore):
    """SQLite-backed store for cluster redundancy policy and backup targets."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS redundancy_policy (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        home_priority TEXT NOT NULL DEFAULT '[]',
        bus_priority TEXT NOT NULL DEFAULT '[]',
        failover_threshold_secs INTEGER NOT NULL DEFAULT 600,
        bus_independent_failover INTEGER NOT NULL DEFAULT 1,
        llm_stage_pins TEXT NOT NULL DEFAULT '{}',
        updated_at INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS redundancy_targets (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('local_mount', 'smb', 'nfs', 'sftp', 's3', 'taos_buddy')),
        location_ref TEXT NOT NULL,
        live_sync_enabled INTEGER NOT NULL DEFAULT 0,
        snapshot_interval_secs INTEGER NOT NULL DEFAULT 3600,
        secret_ref TEXT,
        last_synced_at INTEGER,
        last_manifest_counter INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    );

    CREATE INDEX IF NOT EXISTS idx_redundancy_targets_kind ON redundancy_targets(kind);
    """

    async def _post_init(self) -> None:
        await self._db.execute("PRAGMA foreign_keys = ON")
        # Ensure default policy row exists
        await self._db.execute(
            """
            INSERT OR IGNORE INTO redundancy_policy (id, updated_at)
            VALUES (1, ?)
            """,
            (int(time.time()),),
        )
        await self._db.commit()

    # -----------------------------
    # Policy methods
    # -----------------------------

    async def get_policy(self) -> dict[str, Any]:
        """Return the current redundancy policy."""
        row = await (
            await self._db.execute(
                "SELECT home_priority, bus_priority, failover_threshold_secs, "
                "bus_independent_failover, llm_stage_pins FROM redundancy_policy WHERE id = 1"
            )
        ).fetchone()
        if row is None:
            return {
                "home_priority": [],
                "bus_priority": [],
                "failover_threshold_secs": 600,
                "bus_independent_failover": True,
                "llm_stage_pins": {},
            }
        return {
            "home_priority": json.loads(row[0]),
            "bus_priority": json.loads(row[1]),
            "failover_threshold_secs": row[2],
            "bus_independent_failover": bool(row[3]),
            "llm_stage_pins": json.loads(row[4]),
        }

    async def update_policy(
        self,
        home_priority: list[str] | None = None,
        bus_priority: list[str] | None = None,
        failover_threshold_secs: int | None = None,
        bus_independent_failover: bool | None = None,
        llm_stage_pins: dict[str, dict] | None = None,
    ) -> dict[str, Any]:
        """Update the redundancy policy with validated values."""
        current = await self.get_policy()

        if home_priority is not None:
            current["home_priority"] = home_priority
        if bus_priority is not None:
            current["bus_priority"] = bus_priority
        if failover_threshold_secs is not None:
            if failover_threshold_secs < 60:
                raise ValueError("failover_threshold_secs must be at least 60")
            current["failover_threshold_secs"] = failover_threshold_secs
        if bus_independent_failover is not None:
            current["bus_independent_failover"] = bus_independent_failover
        if llm_stage_pins is not None:
            current["llm_stage_pins"] = llm_stage_pins

        now = int(time.time())
        await self._db.execute(
            """
            UPDATE redundancy_policy SET
                home_priority = ?,
                bus_priority = ?,
                failover_threshold_secs = ?,
                bus_independent_failover = ?,
                llm_stage_pins = ?,
                updated_at = ?
            WHERE id = 1
            """,
            (
                json.dumps(current["home_priority"]),
                json.dumps(current["bus_priority"]),
                current["failover_threshold_secs"],
                int(current["bus_independent_failover"]),
                json.dumps(current["llm_stage_pins"]),
                now,
            ),
        )
        await self._db.commit()
        return current

    # -----------------------------
    # Target methods
    # -----------------------------

    async def list_targets(self) -> list[dict[str, Any]]:
        """Return all backup targets (credentials redacted)."""
        rows = await (
            await self._db.execute(
                "SELECT id, name, kind, location_ref, live_sync_enabled, "
                "snapshot_interval_secs, secret_ref, last_synced_at, "
                "last_manifest_counter, last_error, created_at, updated_at "
                "FROM redundancy_targets ORDER BY created_at"
            )
        ).fetchall()
        targets = []
        for row in rows:
            target = {
                "id": row[0],
                "name": row[1],
                "kind": row[2],
                "location_ref": row[3],
                "live_sync_enabled": bool(row[4]),
                "snapshot_interval_secs": row[5],
                "secret_ref": row[6] if row[6] else None,
                "last_synced_at": row[7],
                "last_manifest_counter": row[8],
                "last_error": row[9],
                "created_at": row[10],
                "updated_at": row[11],
            }
            # Redact secret_ref for API responses (never return actual secret)
            if target["secret_ref"]:
                target["secret_ref"] = "***"
            targets.append(target)
        return targets

    async def get_target(self, target_id: str) -> dict[str, Any] | None:
        """Return a single backup target by ID (credentials redacted)."""
        row = await (
            await self._db.execute(
                "SELECT id, name, kind, location_ref, live_sync_enabled, "
                "snapshot_interval_secs, secret_ref, last_synced_at, "
                "last_manifest_counter, last_error, created_at, updated_at "
                "FROM redundancy_targets WHERE id = ?",
                (target_id,),
            )
        ).fetchone()
        if row is None:
            return None
        target = {
            "id": row[0],
            "name": row[1],
            "kind": row[2],
            "location_ref": row[3],
            "live_sync_enabled": bool(row[4]),
            "snapshot_interval_secs": row[5],
            "secret_ref": row[6] if row[6] else None,
            "last_synced_at": row[7],
            "last_manifest_counter": row[8],
            "last_error": row[9],
            "created_at": row[10],
            "updated_at": row[11],
        }
        if target["secret_ref"]:
            target["secret_ref"] = "***"
        return target

    async def create_target(
        self,
        target_id: str,
        name: str,
        kind: str,
        location_ref: str,
        live_sync_enabled: bool = False,
        snapshot_interval_secs: int = 3600,
        secret_ref: str | None = None,
    ) -> dict[str, Any]:
        """Create a new backup target."""
        valid_kinds = {"local_mount", "smb", "nfs", "sftp", "s3", "taos_buddy"}
        if kind not in valid_kinds:
            raise ValueError(f"Invalid target kind: {kind}. Must be one of {valid_kinds}")

        now = int(time.time())
        await self._db.execute(
            """
            INSERT INTO redundancy_targets (
                id, name, kind, location_ref, live_sync_enabled,
                snapshot_interval_secs, secret_ref, last_synced_at,
                last_manifest_counter, last_error, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                target_id,
                name,
                kind,
                location_ref,
                int(live_sync_enabled),
                snapshot_interval_secs,
                secret_ref,
                None,
                0,
                None,
                now,
                now,
            ),
        )
        await self._db.commit()
        return await self.get_target(target_id)

    async def update_target(
        self,
        target_id: str,
        name: str | None = None,
        kind: str | None = None,
        location_ref: str | None = None,
        live_sync_enabled: bool | None = None,
        snapshot_interval_secs: int | None = None,
        secret_ref: str | None = None,
        last_synced_at: int | None = None,
        last_manifest_counter: int | None = None,
        last_error: str | None = None,
    ) -> dict[str, Any] | None:
        """Update an existing backup target."""
        current = await self.get_target(target_id)
        if current is None:
            return None

        if kind is not None:
            valid_kinds = {"local_mount", "smb", "nfs", "sftp", "s3", "taos_buddy"}
            if kind not in valid_kinds:
                raise ValueError(f"Invalid target kind: {kind}. Must be one of {valid_kinds}")

        updates = []
        params = []
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if kind is not None:
            updates.append("kind = ?")
            params.append(kind)
        if location_ref is not None:
            updates.append("location_ref = ?")
            params.append(location_ref)
        if live_sync_enabled is not None:
            updates.append("live_sync_enabled = ?")
            params.append(int(live_sync_enabled))
        if snapshot_interval_secs is not None:
            updates.append("snapshot_interval_secs = ?")
            params.append(snapshot_interval_secs)
        if secret_ref is not None:
            updates.append("secret_ref = ?")
            params.append(secret_ref)
        if last_synced_at is not None:
            updates.append("last_synced_at = ?")
            params.append(last_synced_at)
        if last_manifest_counter is not None:
            updates.append("last_manifest_counter = ?")
            params.append(last_manifest_counter)
        if last_error is not None:
            updates.append("last_error = ?")
            params.append(last_error)

        if not updates:
            return current

        updates.append("updated_at = ?")
        params.append(int(time.time()))
        params.append(target_id)

        await self._db.execute(
            f"UPDATE redundancy_targets SET {', '.join(updates)} WHERE id = ?", params
        )
        await self._db.commit()
        return await self.get_target(target_id)

    async def delete_target(self, target_id: str) -> bool:
        """Delete a backup target. Returns True if deleted."""
        cursor = await self._db.execute(
            "DELETE FROM redundancy_targets WHERE id = ?", (target_id,)
        )
        await self._db.commit()
        return cursor.rowcount > 0

    # -----------------------------
    # Status methods
    # -----------------------------

    async def get_status(self) -> dict[str, Any]:
        """Return current redundancy status including sync state."""
        policy = await self.get_policy()
        targets = await self.list_targets()

        # Compute tier based on configured priorities and targets
        tier = self._compute_tier(policy, targets)

        return {
            "policy": policy,
            "tier": tier,
            "targets": targets,
            "home_epoch": 0,  # Placeholder - would be updated by sync process
            "bus_epoch": 0,   # Placeholder - would be updated by sync process
        }

    def _compute_tier(self, policy: dict[str, Any], targets: list[dict[str, Any]]) -> int:
        """Compute redundancy tier (0-3) based on policy and targets."""
        # Tier 0: No redundancy configured
        if not policy["home_priority"] and not policy["bus_priority"] and not targets:
            return 0

        has_live_sync = any(t["live_sync_enabled"] for t in targets)

        # Tier 3: Full bus + home priority with live sync
        if policy["home_priority"] and policy["bus_priority"] and has_live_sync:
            return 3

        # Tier 2: Home priority + at least one live sync target
        if policy["home_priority"] and has_live_sync:
            return 2

        # Tier 1: Home priority configured but no live sync targets
        if policy["home_priority"] and not has_live_sync:
            return 1

        return 1
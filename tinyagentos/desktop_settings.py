from __future__ import annotations

import json

from tinyagentos.base_store import BaseStore

DEFAULT_SETTINGS = {
    "mode": "dark",
    "accentColor": "#667eea",
    # Must match the frontend's own boot-time default (theme-store's
    # DEFAULT_WP, "graphite"). "default" is a real, selectable wallpaper
    # ("Classic") elsewhere in the catalog, so it cannot double as the
    # "nothing saved yet" sentinel without colliding with that choice.
    "wallpaper": "graphite",
    # The lock screen shows the desktop's picture unless the owner picks one.
    "lockOwn": False,
    "lockWallpaper": "",
    "wallpaperScheme": "dark",
    "dockMagnification": False,
    "topBarOpacity": 0.95,
}

DEFAULT_DOCK = {
    "pinned": ["messages", "agents", "files", "store", "settings"],
    "iconSize": "medium",
    "position": "bottom",
}


def _merge(defaults: str, saved: str, updates: str) -> str:
    """One row merged: whole top-level values, the newest winning."""
    return json.dumps({**json.loads(defaults), **json.loads(saved), **json.loads(updates)})


class DesktopSettingsStore(BaseStore):
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS desktop_settings (
        user_id TEXT NOT NULL,
        key TEXT NOT NULL,
        value TEXT NOT NULL DEFAULT '{}',
        PRIMARY KEY (user_id, key)
    );
    """

    async def _post_init(self) -> None:
        assert self._db is not None
        await self._db.create_function("taos_merge", 3, _merge, deterministic=True)

    async def _get(self, user_id: str, key: str, default: dict) -> dict:
        assert self._db is not None
        cursor = await self._db.execute(
            "SELECT value FROM desktop_settings WHERE user_id = ? AND key = ?",
            (user_id, key),
        )
        row = await cursor.fetchone()
        if row:
            saved = json.loads(row[0])
            merged = {**default, **saved}
            return merged
        return dict(default)

    async def _set(self, user_id: str, key: str, value: dict) -> None:
        assert self._db is not None
        await self._db.execute(
            "INSERT INTO desktop_settings (user_id, key, value) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
            (user_id, key, json.dumps(value)),
        )
        await self._db.commit()

    async def get_settings(self, user_id: str) -> dict:
        settings = await self._get(user_id, "settings", DEFAULT_SETTINGS)
        dock = await self.get_dock(user_id)
        settings["dock"] = dock
        return settings

    async def update_settings(self, user_id: str, updates: dict) -> None:
        # Read-merge-write, not replace: a partial payload (e.g. only
        # {"wallpaper": ...}) must never wipe other saved settings fields.
        # Dock lives in its own separate row (see update_dock below), so a
        # Dock-only save can never reach this row at all (#1603, #1601).
        # One statement: two saves that overlap cannot lose each other's fields.
        assert self._db is not None
        updates = dict(updates)
        await self._db.execute(
            "INSERT INTO desktop_settings (user_id, key, value) VALUES (?, 'settings', ?) "
            "ON CONFLICT(user_id, key) DO UPDATE SET value = taos_merge(?, value, ?)",
            (user_id, json.dumps({**DEFAULT_SETTINGS, **updates}),
             json.dumps(DEFAULT_SETTINGS), json.dumps(updates)),
        )
        await self._db.commit()

    async def get_dock(self, user_id: str) -> dict:
        return await self._get(user_id, "dock", DEFAULT_DOCK)

    async def update_dock(self, user_id: str, updates: dict) -> None:
        # Read-merge-write, not replace, and its own row separate from
        # "settings" — a partial Dock save can never clear the wallpaper (or
        # any other settings field) and vice versa (#1603, #1601).
        current = await self.get_dock(user_id)
        current.update(updates)
        await self._set(user_id, "dock", current)

    async def get_windows(self, user_id: str) -> list:
        data = await self._get(user_id, "windows", {"positions": []})
        return data.get("positions", [])

    async def save_windows(self, user_id: str, positions: list) -> None:
        await self._set(user_id, "windows", {"positions": positions})

    async def get_widgets(self, user_id: str) -> list:
        data = await self._get(user_id, "widgets", {"widgets": []})
        return data.get("widgets", [])

    async def save_widgets(self, user_id: str, widgets: list) -> None:
        await self._set(user_id, "widgets", {"widgets": widgets})

    async def get_preference(self, user_id: str, namespace: str) -> dict:
        """Get a namespaced preference blob.

        Used for any user-facing setting that should follow the user across
        devices — weather location, temperature units, app-specific
        defaults, etc. Returns an empty dict when nothing has been saved
        for this namespace yet; callers layer their own defaults on top.
        """
        safe_key = f"pref:{namespace}"
        return await self._get(user_id, safe_key, {})

    async def save_preference(self, user_id: str, namespace: str, value: dict) -> None:
        """Replace the full preference blob for a namespace.

        Callers that only want to patch one field should read + merge
        client-side before calling this, or use a narrower endpoint.
        """
        safe_key = f"pref:{namespace}"
        await self._set(user_id, safe_key, value)

    async def export_all(self) -> dict:
        """Every user's settings rows, keyed by user then row key (backup
        export, #620).

        Values are the stored JSON blobs parsed back to objects. The
        ``pref:<namespace>`` keys keep their prefix so a future import can
        restore each row verbatim.
        """
        assert self._db is not None
        cursor = await self._db.execute(
            "SELECT user_id, key, value FROM desktop_settings "
            "ORDER BY user_id, key"
        )
        rows = await cursor.fetchall()
        export: dict[str, dict] = {}
        for user_id, key, value in rows:
            try:
                parsed = json.loads(value)
            except (ValueError, TypeError):
                parsed = value
            export.setdefault(user_id, {})[key] = parsed
        return export

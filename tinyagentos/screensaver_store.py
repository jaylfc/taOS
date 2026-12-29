"""Screensaver settings kept for one person on the controller.

The list of rows is ``shared/scene/settings.json``. Pages, the command and
this store all read that file. Only rows kept for the person (``kept`` P,
and a kind this route can check) are written. Device rows and power rows
are listed so every screen shows the same words and defaults, and they are
not stored here. A missing file is "nothing saved yet". A file that cannot
be read is an error, never the defaults.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_text

logger = logging.getLogger(__name__)

CATALOG_PATH = Path(__file__).resolve().parents[1] / "shared" / "scene" / "settings.json"
_WRITABLE = frozenset({"choice", "percent", "object"})
_KINDS = _WRITABLE | frozenset({"time_range", "actions", "status", "agent_list"})
_KEPT = frozenset({"P", "D", "L", None})
_PUBLIC = ("key", "words", "line", "group", "kind", "choices", "default", "kept", "note")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_catalog: dict | None = None
_stores: dict[str, "ScreensaverStore"] = {}
_stores_guard = threading.Lock()


class SettingsRefusal(Exception):
    def __init__(self, error: str):
        self.error = error
        super().__init__(error)


class SettingsUnreadable(Exception):
    """``which`` is ``list`` (the shared file) or ``saved`` (this person)."""

    def __init__(self, which: str):
        self.which = which
        super().__init__(which)


def load_catalog() -> dict:
    global _catalog
    if _catalog is None:
        _catalog = _read_catalog()
    return _catalog


def _read_catalog() -> dict:
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        logger.exception("screensaver settings list could not be read")
        raise SettingsUnreadable("list") from exc
    rows = data.get("rows") if isinstance(data, dict) else None
    words = data.get("search_words") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not isinstance(words, list) or data.get("v") != 1:
        logger.error("screensaver settings list has the wrong shape")
        raise SettingsUnreadable("list")
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") not in _KINDS or row.get("kept") not in _KEPT:
            logger.error("screensaver settings list has a bad row")
            raise SettingsUnreadable("list")
        key = row.get("key")
        if not isinstance(key, str) or key in seen or not isinstance(row.get("words"), str):
            logger.error("screensaver settings list has a bad key")
            raise SettingsUnreadable("list")
        seen.add(key)
    return data


def _row(key: str) -> dict:
    for row in load_catalog()["rows"]:
        if row["key"] == key:
            return row
    raise SettingsRefusal("unknown setting")


def _writable(row: dict) -> bool:
    return row.get("kept") == "P" and row.get("kind") in _WRITABLE


def _matches(value, item) -> bool:
    # True == 1 in Python. The type has to match as well, or a boolean
    # would pass as a number that is one of the choices.
    return value == item and type(value) is type(item)


def _check(row: dict, value) -> None:
    kind = row["kind"]
    choices = row["choices"]
    if kind == "choice":
        allowed = [item["value"] for item in choices]
        if any(_matches(value, item) for item in allowed):
            return
    elif kind == "percent":
        low, high = choices["min"], choices["max"]
        step = choices.get("step", 1)
        if type(value) is int and low <= value <= high and (value - low) % step == 0:
            return
    elif kind == "object" and value == {}:
        # No scene package has declared an option yet. Empty means the
        # scene's own defaults. Anything else is outside the choices.
        return
    raise SettingsRefusal("value is not one of the choices")


def present(saved: dict) -> dict:
    catalog = load_catalog()
    rows = []
    for row in catalog["rows"]:
        shown = {field: row[field] for field in _PUBLIC if field in row}
        writable = _writable(row)
        shown["writable"] = writable
        if writable and row["key"] in saved:
            shown["value"] = saved[row["key"]]
        else:
            shown["value"] = row["default"]
        rows.append(shown)
    return {"v": catalog["v"], "search_words": list(catalog["search_words"]), "rows": rows}


class ScreensaverStore:
    def __init__(self, data_dir: Path):
        self._root = Path(data_dir) / "screensaver"
        self._lock = threading.Lock()

    def _file(self, user_id: str) -> Path:
        if not isinstance(user_id, str) or _ID.fullmatch(user_id) is None:
            logger.error("refusing a screensaver settings path for this account id")
            raise SettingsUnreadable("saved")
        return self._root / f"{user_id}.json"

    def _read(self, path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}  # nothing saved yet; anything else in the way is an error
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            logger.exception("saved screensaver settings could not be read")
            raise SettingsUnreadable("saved") from exc
        values = data.get("values") if isinstance(data, dict) else None
        if not isinstance(values, dict) or data.get("v") != 1:
            logger.error("saved screensaver settings have the wrong shape")
            raise SettingsUnreadable("saved")
        return dict(values)

    def _write(self, path: Path, values: dict) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(path.parent, 0o700)
            atomic_write_text(
                path,
                json.dumps({"v": 1, "values": values}, indent=2, sort_keys=True) + "\n",
                mode=0o600,
            )
        except OSError as exc:
            logger.exception("saved screensaver settings could not be written")
            raise SettingsUnreadable("saved") from exc

    def view(self, user_id: str) -> dict:
        with self._lock:
            saved = self._read(self._file(user_id))
        return present(saved)

    def save(self, user_id: str, key: str, value) -> dict:
        row = _row(key)
        if not _writable(row):
            raise SettingsRefusal("this setting is not kept for the person on the controller")
        _check(row, value)
        with self._lock:
            path = self._file(user_id)
            saved = self._read(path)
            saved[key] = value
            self._write(path, saved)
        return present(saved)


def store_for(data_dir: Path) -> ScreensaverStore:
    key = str(Path(data_dir).resolve())
    with _stores_guard:
        store = _stores.get(key)
        if store is None:
            store = ScreensaverStore(Path(key))
            _stores[key] = store
        return store

"""Stored, hot-reloaded homes for content kinds.

One small JSON file (``<data dir>/storage-homes.json``) records, per content
kind, where NEW data lands (``home``), every root that may hold existing data
(``roots``, home first) and which drive each root is on (``drives``).  It is re-read whenever the file changes, so a
change made through the API is seen by every reader in the same process with
no restart.  Writes are atomic.  A corrupt file raises ``HomesFileError``
rather than silently sending data to the default location.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_text

HOMES_FILE_ENV = "TAOS_STORAGE_HOMES_FILE"
_PROJECT_DIR = Path(__file__).resolve().parents[2]
_lock = threading.Lock()
_write_lock = threading.Lock()
_cache: dict = {"key": None, "data": {"content": {}}}


class HomesFileError(RuntimeError):
    """The stored homes file exists but cannot be read."""


def homes_path() -> Path:
    override = os.environ.get(HOMES_FILE_ENV)
    if override:
        return Path(override)
    data_dir = os.environ.get("TAOS_DATA_DIR")
    return (Path(data_dir) if data_dir else _PROJECT_DIR / "data") / "storage-homes.json"


def _load() -> dict:
    path = homes_path()
    try:
        st = path.stat()
    except FileNotFoundError:
        return {"content": {}}
    key = (str(path), st.st_mtime_ns, st.st_size, st.st_ino)
    with _lock:
        if _cache["key"] == key:
            return _cache["data"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        content = data["content"]
        if not isinstance(content, dict):
            raise TypeError("content is not an object")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HomesFileError(f"cannot read storage homes file {path}: {exc}") from exc
    with _lock:
        _cache["key"], _cache["data"] = key, data
    return data


def entry(kind: str) -> dict | None:
    return _load()["content"].get(kind)


def fault() -> str | None:
    """The one-line reason the stored homes file cannot be trusted, else None.

    Non-raising: this is what lets the controller start with a damaged file. Two
    situations count as a fault: the file cannot be read at all, and an entry that
    exists but carries no ``home`` -- that one must never fall back silently to the
    system disk.
    """
    try:
        data = _load()
    except HomesFileError as exc:
        return str(exc)
    for kind, e in (data.get("content") or {}).items():
        if isinstance(e, dict) and "home" not in e:
            return (f"storage homes entry {kind!r} has no home; refusing to fall "
                    f"back to the system disk")
    return None


def home_for(kind: str) -> Path | None:
    e = entry(kind)
    return Path(e["home"]) if e and e.get("home") else None


def roots_for(kind: str) -> list[Path]:
    e = entry(kind)
    return [Path(r) for r in (e or {}).get("roots", [])]


def all_entries() -> dict:
    return dict(_load()["content"])


def root_drives() -> list[tuple[str, dict]]:
    """``(root, {area_id, mount_point, name})`` for every root on an adopted drive."""
    found = []
    for e in all_entries().values():
        drives = dict(e.get("drives") or {})
        if e.get("home") and e.get("mount_point"):
            drives.setdefault(e["home"], {
                "area_id": e.get("area_id"), "mount_point": e["mount_point"],
                "name": e["mount_point"],
            })
        found.extend(drives.items())
    return found


def set_home(kind: str, home: Path, *, area_id: str, mount_point: str,
             name: str | None = None, seed_roots: list[Path] | None = None) -> dict:
    """Make ``home`` the home for ``kind``; every earlier root stays readable."""
    # A damaged homes file is refused, not written over: with the file unreadable
    # we cannot see the entries a write would clobber.
    broken = fault()
    if broken is not None:
        raise HomesFileError(broken)
    with _write_lock:
        data = {"content": all_entries()}
        prior = [str(r) for r in roots_for(kind)] or [str(r) for r in (seed_roots or [])]
        roots = [str(home)] + [r for r in prior if r != str(home)]
        old = entry(kind) or {}
        drives = dict(old.get("drives") or {})
        if old.get("home") and old.get("mount_point"):
            # A file written without ``drives`` only knows the current home's
            # drive; keep it, or that folder stops being checked.
            drives.setdefault(old["home"], {
                "area_id": old.get("area_id"), "mount_point": old["mount_point"],
                "name": old["mount_point"],
            })
        drives[str(home)] = {
            "area_id": area_id, "mount_point": mount_point, "name": name or mount_point,
        }
        data["content"][kind] = {
            "home": str(home), "roots": roots, "area_id": area_id,
            "mount_point": mount_point, "drives": drives,
        }
        path = homes_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
        return data["content"][kind]

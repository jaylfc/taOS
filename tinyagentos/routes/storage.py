"""Storage summary — primary home capacity plus this device's local cache.

GET /api/storage/summary returns the signed-in person's primary home
(device name, capacity, free space, reachability) and this device's cache
usage (used, limit, device free bytes).

The primary home comes from the storage engine (tsk-v4vecx), which records
a person's primary home and exposes its capacity and free space through the
controller API. Until that engine lands, the route degrades to
primary_home: null and local-only numbers; tests fake the storage call.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request

from tinyagentos.auth_context import CurrentUser, current_user

router = APIRouter()

# Cache root on this device. The storage engine (tsk-v4vecx) owns the
# primary-home record; the cache limit is sized from the local disk.
_CACHE_DIR_NAME = "cache"


def _cache_dir(app) -> Path:
    return Path(app.state.config_path.parent) / _CACHE_DIR_NAME


def _dir_size(path: Path) -> int:
    """Return total size of a directory in bytes."""
    if not path.exists():
        return 0
    total = 0
    try:
        for entry in path.rglob("*"):
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _local_cache_summary(app) -> dict[str, int]:
    """This device's cache usage: used, limit, and device free bytes."""
    data_dir = Path(app.state.config_path.parent)
    try:
        usage = shutil.disk_usage(data_dir)
    except OSError:
        return {"cache_used_bytes": 0, "cache_limit_bytes": 0, "device_free_bytes": 0}
    cache_limit = usage.total // 4
    return {
        "cache_used_bytes": _dir_size(_cache_dir(app)),
        "cache_limit_bytes": cache_limit,
        "device_free_bytes": usage.free,
    }


async def _primary_home(user_id: str) -> dict[str, Any] | None:
    """The signed-in person's primary home from the storage engine.

    Returns None when the person has no primary home. When the home is
    unreachable, returns the last known values with reachable: false.
    """
    try:
        from tinyagentos.storage_engine import get_primary_home  # tsk-v4vecx
    except ImportError:
        # Engine not landed yet: no primary home known.
        return None
    return await get_primary_home(user_id)


@router.get("/api/storage/summary")
async def storage_summary(request: Request, user: CurrentUser = Depends(current_user)):
    """Return the signed-in person's storage summary.

    Only the caller's own primary home is ever returned. When the person has
    no primary home, primary_home is null and the UI shows local storage as
    today. When the home is unreachable, the last known values are returned
    with reachable: false.
    """
    primary_home = await _primary_home(user.user_id)
    local = _local_cache_summary(request.app)
    return {"primary_home": primary_home, "local": local}

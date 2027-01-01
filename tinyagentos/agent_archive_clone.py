"""Clone-from-archive into a NEW identity (jaylfc/taOS#126).

Extracted from ``routes/agent_archive.py`` so the archive lifecycle module does
not grow past its file-size baseline (lead ruling on tsk-mrtjby, 2026-12-11):
the clone is an independent feature with its own module, and the baselined
archive module keeps no clone code.

A clone differs from ``restore_archived`` (same identity: the agent returns
under its original slug and canonical id). A clone is a brand-new agent:

* a fresh system id (a new ``id``, distinct from the source's),
* a fresh slug derived from the source name (``<name>-clone``, made unique
  against the live list),
* a memory database that is COPIED, not shared or symlinked (the decision's
  binding constraint: "memory copied not shared").

The source archive entry is left intact, so the original can still be restored
or purged. No container is created and nothing is scheduled: the clone is added
to the config in a stopped state, ready to deploy.
"""

from __future__ import annotations

import logging
import shutil
import uuid

from fastapi import Request

from tinyagentos.agent_db import get_agent_db
from tinyagentos.config import save_config_locked, unique_agent_slug

logger = logging.getLogger(__name__)


async def clone_archived(request: Request, archive_id: str) -> dict:
    """Clone an archived agent into a NEW identity (jaylfc/taOS#126).

    Returns ``{"error": ..., "status_code": ...}`` on failure so callers can
    re-raise as JSONResponse.
    """
    config = request.app.state.config
    entry = next((a for a in config.archived_agents if a.get("id") == archive_id), None)
    if entry is None:
        return {"error": f"Archived agent '{archive_id}' not found", "status_code": 404}

    original = entry.get("original", {}) or {}
    source_slug = entry.get("archived_slug") or original.get("name")
    if not source_slug:
        return {"error": "Archive entry is corrupted (no slug)", "status_code": 500}

    # 1) New identity: a fresh slug under the source name, made unique against
    #    the live list, and a fresh system id.
    try:
        clone_slug = unique_agent_slug(config, f"{source_slug}-clone")
    except ValueError:
        return {"error": "Could not resolve a unique clone slug", "status_code": 500}
    clone_id = uuid.uuid4().hex[:12]

    # 2) Copy the memory database (not share, not symlink). Resolve the source
    #    db from the archived agent's own config; when it has none (a tombstone
    #    or an agent that never indexed), the clone starts with an empty memory.
    source_agent = dict(original)
    source_agent["name"] = source_slug
    source_db = get_agent_db(source_agent)
    source_db_path = source_db.db_path if source_db is not None else None

    clone_index = f"{clone_slug}-memory"
    import tinyagentos.agent_db as agent_db_mod
    clone_db_path = agent_db_mod.QMD_CACHE_DIR / f"{clone_index}.sqlite"
    memory_copied = False
    if source_db_path is not None and source_db_path.exists():
        try:
            clone_db_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_db_path, clone_db_path)
            memory_copied = True
        except Exception as exc:  # noqa: BLE001
            logger.warning("clone: memory copy failed for %s: %s", source_slug, exc)
            return {
                "error": f"clone failed: memory copy failed: {exc}",
                "status_code": 500,
            }

    # 3) Build the clone's config entry: new id, new slug, new memory index,
    #    source link back to the original archive, stopped (never auto-started).
    clone_agent = dict(original)
    clone_agent["name"] = clone_slug
    clone_agent["id"] = clone_id
    clone_agent["status"] = "stopped"
    clone_agent["host"] = ""
    clone_agent["qmd_index"] = clone_index
    clone_agent.pop("qmd_db_path", None)
    clone_agent.pop("chat_channel_id", None)
    clone_agent["cloned_from_archive_id"] = archive_id
    clone_agent["cloned_from_name"] = source_slug
    clone_agent.pop("registry_canonical_id", None)

    # 4) Append the clone and drop any stale deploy task for the new slug. The
    #    source archive entry is untouched.
    config.agents.append(clone_agent)
    _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
    if _deploy_tasks is not None:
        _deploy_tasks.pop(clone_slug, None)

    try:
        await save_config_locked(config, config.config_path)
    except Exception as exc:  # noqa: BLE001
        # Roll back the in-memory append before returning 500.
        config.agents = [a for a in config.agents if a.get("name") != clone_slug]
        logger.warning("clone: save_config_locked failed for %s: %s", clone_slug, exc)
        return {"error": f"clone failed: config save failed: {exc}", "status_code": 500}

    return {
        "status": "cloned",
        "name": clone_slug,
        "id": clone_id,
        "source_archive_id": archive_id,
        "source_name": source_slug,
        "memory_copied": memory_copied,
    }
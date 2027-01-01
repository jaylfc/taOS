"""Shared registry registration and rollback helpers for agent creation routes.

Used by ``POST /api/agents``, JSON import, and Hermes bundle import so every
newly created config agent carries a ``registry_canonical_id`` from birth and
never leaves an orphan registry row if saving ``config.yaml`` fails.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from fastapi.responses import JSONResponse

from tinyagentos.config import _config_lock, load_config

logger = logging.getLogger(__name__)


async def register_config_agent_for_request(
    request, display_name: str, framework: str | None = None,
) -> tuple[str | None, JSONResponse | None]:
    """Register a newly created or imported config agent in ``agent_registry``.

    Returns ``(canonical_id, None)`` on success (or ``(None, None)`` when no
    initialized registry is attached to ``request.app.state``), or
    ``(None, error_response)`` when registration fails.
    """
    ar = getattr(request.app.state, "agent_registry", None)
    if ar is None or getattr(ar, "_db", None) is None:
        return None, None
    user_id = getattr(request.state, "user_id", None) or ""
    if not user_id:
        auth_mgr = getattr(request.app.state, "auth", None)
        owner = await asyncio.to_thread(auth_mgr.get_primary_user) if auth_mgr is not None else None
        user_id = (owner or {}).get("id") or ""
    try:
        rec = await ar.register(
            framework=framework or "none",
            display_name=display_name,
            user_id=user_id,
        )
    except ValueError as e:
        return None, JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logger.exception("agent_registry.register(%s) failed", display_name)
        return None, JSONResponse(
            {"error": "Could not register agent in registry"}, status_code=500,
        )
    return rec.get("canonical_id"), None


async def rollback_registered_agent(request, canonical_id: str | None) -> None:
    """Delete a freshly registered registry row after a failed config save."""
    if not canonical_id:
        return
    ar = getattr(request.app.state, "agent_registry", None)
    if ar is None or getattr(ar, "_db", None) is None:
        return
    try:
        await ar.delete(canonical_id)
    except Exception:  # noqa: BLE001 - best-effort cleanup on an error path
        logger.exception("agent_registry.delete(%s) rollback failed", canonical_id)


def _canonical_id_on_disk(config_path, canonical_id: str | None) -> bool | None:
    """Whether *canonical_id* is already persisted in *config_path*.

    Returns None when the file is there but cannot be read, so the caller never
    mistakes "unknown" for "not saved".
    """
    if not canonical_id or not config_path:
        return False
    try:
        if not config_path.exists():
            return False
        loaded = load_config(config_path)
    except Exception:  # noqa: BLE001 - unreadable disk config: unknown, not absent
        logger.exception("could not read %s back after a failed save", config_path)
        return None
    return any(
        isinstance(a, dict) and a.get("registry_canonical_id") == canonical_id
        for a in getattr(loaded, "agents", [])
    )


async def persist_registered_agent(
    request,
    config,
    agent: dict,
    display_name: str,
    *,
    save_fn: Callable[..., Awaitable[None]],
    framework: str | None = None,
    cleanup_fn: Callable[[], None] | None = None,
) -> JSONResponse | None:
    """Register *agent*, append it to *config*, and save; roll back on error.

    If *save_fn* raises *after* atomically replacing ``config.yaml`` on disk
    (so ``canonical_id`` is already persisted), keep both the config entry and
    the registry row, log a warning, and continue as success. If the file cannot
    be read back, keep both as well but report the failed save.
    """
    canonical_id, reg_err = await register_config_agent_for_request(
        request, display_name, framework=framework or agent.get("framework") or "none",
    )
    if reg_err is not None:
        if cleanup_fn is not None:
            cleanup_fn()
        return reg_err
    if canonical_id:
        agent["registry_canonical_id"] = canonical_id
    config.agents.append(agent)
    try:
        await save_fn(config, config.config_path)
    except Exception as exc:
        # Under the lock every config save takes: a save by another request between
        # the look at the file and the removal would write this entry to disk.
        async with _config_lock:
            on_disk = await asyncio.to_thread(
                _canonical_id_on_disk, getattr(config, "config_path", None), canonical_id,
            )
            if on_disk is False and agent in config.agents:
                config.agents.remove(agent)
        if on_disk is None:
            if cleanup_fn is not None:
                cleanup_fn()  # the upload only; the identity stays
            raise
        if on_disk:
            logger.warning(
                "save_config_locked raised after persisting %s to disk; keeping entry and registry row: %s",
                canonical_id, exc,
            )
            return None
        await rollback_registered_agent(request, canonical_id)
        if cleanup_fn is not None:
            cleanup_fn()
        raise
    return None


async def remove_failed_import_agent(
    request,
    config,
    agent: dict | None,
    *,
    save_fn: Callable[..., Awaitable[None]],
) -> bool:
    """Remove *agent* from *config*, save, and only then delete its registry row.

    If saving *config* fails, keep both the config entry and its registry row
    and return False so neither becomes an orphan.
    """
    if agent is None:
        return False
    canonical_id = agent.get("registry_canonical_id")
    removed = False
    if agent in config.agents:
        config.agents.remove(agent)
        removed = True
    try:
        await save_fn(config, config.config_path)
    except Exception:  # noqa: BLE001 - keep both entry and registry row on save failure
        if removed and agent not in config.agents:
            config.agents.append(agent)
        logger.exception("import cleanup: failed to save config after removing %r; keeping registry row", agent.get("name"))
        return False
    await rollback_registered_agent(request, canonical_id)
    return True

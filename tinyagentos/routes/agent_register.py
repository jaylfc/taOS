"""Shared registry registration and rollback helpers for agent creation routes.

Used by ``POST /api/agents``, JSON import, and Hermes bundle import so every
newly created config agent carries a ``registry_canonical_id`` from birth and
never leaves an orphan registry row if saving ``config.yaml`` fails.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from fastapi.responses import JSONResponse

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
        owner = auth_mgr.get_primary_user() if auth_mgr is not None else None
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
    """Register *agent*, append it to *config*, and save; roll back on error."""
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
    except Exception:
        if agent in config.agents:
            config.agents.remove(agent)
        await rollback_registered_agent(request, canonical_id)
        if cleanup_fn is not None:
            cleanup_fn()
        raise
    return None

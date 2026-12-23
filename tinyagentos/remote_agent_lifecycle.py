"""Delete, restore and purge for an agent on another cluster machine.

The controller's local lifecycle looks containers up by their bare name, which
never finds one on a worker. These paths name the worker, take the agent's
access away before touching the container, and say what is left behind.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid

from fastapi.responses import JSONResponse

from tinyagentos import containers
from tinyagentos.config import save_config_locked

logger = logging.getLogger(__name__)

_GONE = "Instance not found"


def _split(container: str) -> tuple[str, str]:
    worker, _, name = container.partition(":")
    return worker, name


async def cut_registry_tokens(request, canonical_id: str | None) -> None:
    """Refuse every registry token already issued to this identity."""
    registry = getattr(request.app.state, "agent_registry", None)
    if not canonical_id or registry is None or getattr(registry, "_db", None) is None:
        return
    # +1: a token issued in this same second has to fall before the cutoff too.
    await registry.bump_token_min_iat(canonical_id, int(time.time()) + 1)


async def revoke_failed_deploy(request, slug: str, canonical_id: str | None) -> None:
    """A deploy that failed leaves no token that still works."""
    try:
        await asyncio.to_thread(request.app.state.auth.unbind_local_token_agent, slug)
        await cut_registry_tokens(request, canonical_id)
    except Exception:  # noqa: BLE001 - the deploy error must still reach the user
        logger.exception("remote deploy of %s failed: revoking its tokens failed", slug)


async def archive(request, agent: dict, *, revoke_keys, revoke_shelf_grants) -> dict:
    """Revoke the agent's access, stop its container on the worker, archive it."""
    config = request.app.state.config
    slug = agent["name"]
    worker = agent["remote"]
    agent_id = agent.get("id") or uuid.uuid4().hex[:12]
    agent["id"] = agent_id
    short = f"taos-agent-{slug}"
    container = f"{worker}:{short}"

    try:
        await asyncio.to_thread(revoke_keys, request, slug, agent_id)
        await cut_registry_tokens(request, agent.get("registry_canonical_id"))
        await revoke_shelf_grants(request, agent, slug)
    except Exception as exc:  # noqa: BLE001
        logger.warning("archive: credential revoke failed for %s: %s", slug, exc)
        return {"error": f"archive failed: credential revoke failed: {exc}", "status_code": 500}

    stopped = await containers.stop_container(container, force=True)
    output = stopped.get("output") or ""
    gone = _GONE in output
    if stopped.get("success") or "already stopped" in output:
        warning = (
            f"The container {short} still exists on {worker}, stopped. Its access has "
            "been revoked. Purge the archived agent to delete the container."
        )
    elif gone:
        warning = f"There is no container {short} on {worker}. The access has been revoked."
    else:
        warning = (
            f"{worker} could not be reached: the container {short} still exists there and "
            "may still be running. Its access has been revoked. Purge the archived agent "
            f"when {worker} is back to delete the container."
        )

    ts = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    channel_id = agent.get("chat_channel_id")
    if channel_id:
        try:
            await request.app.state.chat_channels.set_settings(channel_id, {
                "archived": True, "archived_at": ts,
                "archived_agent_id": agent_id, "archived_agent_slug": slug,
            })
        except Exception as exc:  # noqa: BLE001
            logger.warning("archive: channel flag failed for %s: %s", channel_id, exc)

    config.agents = [a for a in config.agents if a["name"] != slug]
    # A deploy that never produced a container (and so never a chat) leaves no entry.
    if not (gone and not channel_id):
        config.archived_agents.append({
            "id": agent_id, "archived_at": ts, "archived_slug": slug,
            "container_name": container, "snapshot_name": None, "export_path": None,
            "archive_dir": f"archive/{slug}-{ts}", "original": dict(agent),
        })
    await save_config_locked(config, config.config_path)
    tasks = getattr(request.app.state, "deploy_tasks", None)
    if tasks is not None:
        tasks.pop(slug, None)
    return {
        "status": "archived", "name": slug, "id": agent_id, "archived_at": ts,
        "snapshot_name": None, "export_path": None, "warning": warning,
    }


async def purge_container(container: str) -> JSONResponse | None:
    """Delete an archived agent's container; an answer means the purge must stop."""
    worker, name = _split(container)
    if not name:  # no worker prefix: a local container, best effort as before
        try:
            await containers.destroy_container(container)
        except Exception:  # noqa: BLE001
            pass
        return None
    result = await containers.destroy_container(container)
    if result.get("success") or _GONE in (result.get("output") or ""):
        return None
    return JSONResponse(
        {"error": f"purge stopped: the container {name} still exists on {worker} and could "
                  "not be deleted. Bring the machine back and purge again."},
        status_code=502,
    )


def restore_refusal(request, archive_id: str) -> JSONResponse | None:
    """Restoring onto a worker is not built yet; say so instead of half doing it."""
    entry = next(
        (a for a in request.app.state.config.archived_agents if a.get("id") == archive_id), None)
    worker, name = _split((entry or {}).get("container_name") or "")
    if not name:
        return None
    return JSONResponse(
        {"error": f"Restoring an agent on another machine is not supported yet. Its container "
                  f"{name} is still on {worker}."},
        status_code=409,
    )

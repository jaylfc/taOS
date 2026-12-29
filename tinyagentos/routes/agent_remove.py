"""Remove an agent: ``archive_agent_fully`` and what only it uses.

Moved out of ``agent_archive``, which re-exports it for the routes.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Request

from tinyagentos.agent_db import find_agent
from tinyagentos.config import save_config_locked
from tinyagentos.containers import SNAPSHOT_TIMEOUT_S

logger = logging.getLogger(__name__)


def _archive_timestamp() -> str:
    """UTC timestamp as YYYYMMDDTHHMMSS for archive naming."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")


def _revoke_gateway_keys(request: Request, slug: str, agent_id: str | None) -> None:
    """Revoke the agent's local token, then LLM gateway keys bound to it (by slug and by id).

    Legacy per-agent keys are keyed by the agent NAME (slug); gateway keys may
    be bound to either, so both are revoked.

    Raises when the local token cannot be revoked: an archive that reported
    success while the token still authenticates would leave a live credential
    for an agent the config no longer lists. Callers must stop before
    changing the config.
    """
    from tinyagentos.auth import AuthManager
    from tinyagentos.llm_gateway.auth import revoke_keys_for

    data_dir = request.app.state.data_dir
    # The per-agent local token first: it is bound by name, and a later deploy
    # may take the name. Restore mints a fresh one.
    AuthManager(data_dir).unbind_local_token_agent(slug)
    for principal in {slug, agent_id} - {None, ""}:
        revoke_keys_for(principal, data_dir=data_dir)


async def _revoke_shelf_grants(request: Request, agent: dict, slug: str) -> None:
    """Drop every memory shelf grant tied to an archived agent.

    The agent's own shelf grant, and any person's read grant on that shelf, must
    not outlive the agent: a later agent reusing the slug would otherwise start
    with access it was never given. Raises on a store failure so the archive
    can be retried, like the credential revoke next to it.
    """
    from tinyagentos.agent_grants_store import SHELF_SCOPES

    grants = getattr(request.app.state, "agent_grants", None)
    if grants is None or getattr(grants, "_db", None) is None:
        return
    cid = agent.get("registry_canonical_id")
    if cid:
        await grants.revoke_all_shelf_grants(cid)
    for scope in SHELF_SCOPES:
        await grants.revoke_shelf_grants_on_shelf(scope, slug)


async def archive_agent_fully(request: Request, name: str) -> dict:
    """Archive via incus snapshot. Zero-copy on btrfs/ZFS pools; rsync fallback
    on dir-backed. Container stays intact (snapshots live alongside); restoring
    is snapshot restore. Purge = incus delete.

    Archive target:
      - pool: (default) — snapshot lives in-pool alongside the container.
      - path:/abs/path — export snapshot tarball to that path.
      - s3://bucket — export + upload (not yet implemented; log + skip).

    Returns ``{"error": ..., "status_code": ...}`` on failure so callers
    can re-raise as JSONResponse.
    """
    import json as _json

    from tinyagentos.containers import (
        container_exists,
        resolve_agent_container,
        snapshot_create,
        stop_container,
    )

    config = request.app.state.config
    agent = find_agent(config, name)
    if agent is None:
        return {"error": f"Agent '{name}' not found", "status_code": 404}

    agent_id = agent.get("id")
    if not agent_id:
        import uuid
        agent_id = uuid.uuid4().hex[:12]
        agent["id"] = agent_id

    ts = _archive_timestamp()
    slug = agent["name"]
    container = f"taos-agent-{slug}"
    snapshot_name = f"taos-archive-{ts}"
    data_dir = request.app.state.data_dir
    archive_subdir = f"{slug}-{ts}"
    archive_base = data_dir / "archive" / archive_subdir

    # 0) Probe container existence first. A failed deploy can leave a config
    #    row with no container behind it; in that case we skip stop/snapshot
    #    entirely and decide between hard-delete and tombstone based on
    #    whether there is any history worth preserving.
    has_container = await container_exists(container)

    # 0a) Record lost its container link, or the standard name is gone: probe
    #     the legacy ``taos-<slug>`` convention and display-name variants across
    #     ALL projects before treating this as an orphan row. A record whose
    #     container_name drifted (e.g. an old "test" agent backed by a live
    #     ``taos-test`` container) must NOT be hard-deleted while its container
    #     keeps running -- resolve it and archive it through the snapshot path.
    if not has_container:
        resolved = await resolve_agent_container(slug, agent.get("display_name"))
        if resolved:
            container = resolved
            has_container = True

    if not has_container:
        # Hard-delete when the agent has no chat history and no trace dir —
        # a tombstone for a never-used failed deploy is just archive clutter.
        # Otherwise create a tombstone (no snapshot) so the user can still
        # see it in Archived and purge from there.
        has_chat_history = False
        channel_id = agent.get("chat_channel_id")
        if channel_id:
            try:
                msg_store = request.app.state.chat_messages
                msgs = await msg_store.get_all_messages_for_channel(channel_id)
                has_chat_history = bool(msgs)
            except Exception as exc:  # noqa: BLE001
                logger.warning("archive(orphan): chat check failed for %s: %s", slug, exc)
        trace_dir = data_dir / "trace" / slug
        has_trace_history = trace_dir.exists() and any(trace_dir.iterdir())

        # Always revoke the agent's credentials first; stop if the local token
        # cannot be revoked (see _revoke_gateway_keys).
        try:
            await asyncio.to_thread(_revoke_gateway_keys, request, slug, agent_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("archive(orphan): credential revoke failed for %s: %s", slug, exc)
            return {"error": f"archive failed: credential revoke failed: {exc}", "status_code": 500}
        try:
            await _revoke_shelf_grants(request, agent, slug)
        except Exception as exc:  # noqa: BLE001
            logger.warning("archive(orphan): shelf grant revoke failed for %s: %s", slug, exc)
            return {"error": f"archive failed: shelf grant revoke failed: {exc}", "status_code": 500}
        llm_key = agent.get("llm_key")
        llm_proxy = getattr(request.app.state, "llm_proxy", None)
        if llm_key and llm_proxy:
            try:
                await llm_proxy.delete_agent_key(llm_key)
            except Exception:
                pass

        if not has_chat_history and not has_trace_history:
            # Hard-delete: drop the config row and return. No tombstone for
            # orphan rows from a never-used failed deploy. A DM channel may
            # still exist (created on a prior deploy) with no messages -- archive
            # it with the agent linkage so it is never left as a live orphan.
            if channel_id:
                try:
                    ch_store = request.app.state.chat_channels
                    await ch_store.set_settings(
                        channel_id,
                        {
                            "archived": True,
                            "archived_at": ts,
                            "archived_agent_id": agent_id,
                            "archived_agent_slug": slug,
                        },
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "archive(orphan): channel flag failed for %s: %s",
                        channel_id, exc,
                    )
            config.agents = [a for a in config.agents if a["name"] != name]
            await save_config_locked(config, config.config_path)
            _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
            if _deploy_tasks is not None:
                _deploy_tasks.pop(slug, None)
            try:
                await asyncio.to_thread(request.app.state.auth.unbind_local_token_agent, slug)
            except Exception as exc:  # noqa: BLE001 - best-effort revocation
                logger.warning("archive(orphan): unbind local token for %s failed: %s", slug, exc)
            return {
                "status": "deleted",
                "name": slug,
                "id": agent_id,
                "note": "orphan config row (no container); hard-deleted",
            }

        # Tombstone path: write an archive entry with no snapshot so the
        # user can purge it from the Archived view.
        original_snapshot = dict(agent)
        archive_entry = {
            "id": agent_id,
            "archived_at": ts,
            "archived_slug": slug,
            "snapshot_name": None,
            "export_path": None,
            "archive_dir": f"archive/{archive_subdir}",
            "original": original_snapshot,
        }
        config.agents = [a for a in config.agents if a["name"] != name]
        config.archived_agents.append(archive_entry)
        await save_config_locked(config, config.config_path)
        _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
        if _deploy_tasks is not None:
            _deploy_tasks.pop(slug, None)
        try:
            await asyncio.to_thread(request.app.state.auth.unbind_local_token_agent, slug)
        except Exception as exc:  # noqa: BLE001 - best-effort revocation
            logger.warning("archive(orphan): unbind local token for %s failed: %s", slug, exc)
        return {
            "status": "archived",
            "name": slug,
            "id": agent_id,
            "archived_at": ts,
            "snapshot_name": None,
            "export_path": None,
            "note": "orphan config row (no container); tombstone created",
        }

    # 1) Force-stop the container. Best-effort — container may not exist
    #    (partial deploy), which is fine; the snapshot step below is the gate.
    try:
        await stop_container(container, force=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("archive: stop failed for %s: %s", slug, exc)

    # 2) Create snapshot. If this fails (container not found, pool error, etc.)
    #    we abort without mutating config so the agent stays in the live list.
    try:
        snap_result = await snapshot_create(container, snapshot_name)
    except asyncio.TimeoutError:
        return {
            "error": (
                f"archive failed: snapshot {snapshot_name} on {container} "
                f"did not finish within {SNAPSHOT_TIMEOUT_S}s (dir-backed pools "
                f"copy the full rootfs). Agent left in live list; check "
                f"`incus snapshot list {container}` for a partial taos-archive "
                f"snapshot before retrying."
            ),
            "status_code": 504,
        }

    if not snap_result.get("success"):
        out = (snap_result.get("output") or "").strip()
        return {
            "error": (
                f"archive failed: could not create snapshot {snapshot_name} "
                f"on {container}: {out or 'unknown error'}. "
                f"Agent left in live list — fix container state and retry."
            ),
            "status_code": 500,
        }

    # 3) If archive.target is set to something other than "pool:", export
    #    the snapshot as a tarball. "s3://" is logged + skipped (not yet
    #    implemented per pivot doc §10.2).
    export_path: str | None = None
    archive_target = (config.archive or {}).get("target", "pool:")
    if archive_target and archive_target != "pool:":
        if archive_target.startswith("path:"):
            dest_dir = archive_target[len("path:"):]
            tarball_dir = Path(dest_dir) / archive_subdir
            tarball_dir.mkdir(parents=True, exist_ok=True)
            tarball_path = tarball_dir / f"{snapshot_name}.tar.gz"
            from tinyagentos.containers import _run as _c_run
            ecode, eout = await _c_run([
                "incus", "export", f"{container}/{snapshot_name}",
                str(tarball_path),
            ], timeout=600)
            if ecode == 0:
                export_path = str(tarball_path)
                logger.info("archive: exported snapshot to %s", export_path)
            else:
                logger.warning(
                    "archive: incus export failed for %s/%s: %s — "
                    "snapshot still in-pool, export path not recorded",
                    container, snapshot_name, eout,
                )
        elif archive_target.startswith("s3://"):
            logger.warning(
                "archive: s3 export target '%s' not yet implemented — "
                "snapshot lives in-pool only",
                archive_target,
            )
        else:
            logger.warning("archive: unknown archive.target '%s', ignoring", archive_target)

    # 4) Export chat history to a host-side path alongside any tarball.
    #    Chat is host-owned state; we don't write inside the container.
    channel_id = agent.get("chat_channel_id")
    if channel_id:
        try:
            msg_store = request.app.state.chat_messages
            all_msgs = await msg_store.get_all_messages_for_channel(channel_id)
            chat_export_dir = archive_base / "chat"
            chat_export_dir.mkdir(parents=True, exist_ok=True)
            chat_export_file = chat_export_dir / "chat-export.jsonl"
            try:
                with chat_export_file.open("w", encoding="utf-8") as fh:
                    for m in all_msgs:
                        fh.write(_json.dumps(m, default=str) + "\n")
                chat_export_file.chmod(0o600)
                logger.info(
                    "archive: wrote %d messages to %s", len(all_msgs), chat_export_file
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "archive: chat-export write failed for %s: %s — "
                    "messages still in global DB, re-export safe to retry",
                    slug, exc,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("archive: chat-export failed for %s: %s", slug, exc)

    # 5) Revoke the agent's key-store key (best effort) and every LLM gateway
    #    key bound to the agent. Both stores are local; nothing is gated on a
    #    process. A failed local-token revoke stops here, before the config
    #    moves the agent out of agents, so the archive can be retried.
    try:
        await asyncio.to_thread(_revoke_gateway_keys, request, slug, agent_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("archive: credential revoke failed for %s: %s", slug, exc)
        return {"error": f"archive failed: credential revoke failed: {exc}", "status_code": 500}
    try:
        await _revoke_shelf_grants(request, agent, slug)
    except Exception as exc:  # noqa: BLE001
        logger.warning("archive: shelf grant revoke failed for %s: %s", slug, exc)
        return {"error": f"archive failed: shelf grant revoke failed: {exc}", "status_code": 500}

    # 4b) Flag the channel archived with full metadata.
    if channel_id:
        try:
            ch_store = request.app.state.chat_channels
            await ch_store.set_settings(
                channel_id,
                {
                    "archived": True,
                    "archived_at": ts,
                    "archived_agent_id": agent_id,
                    "archived_agent_slug": slug,
                },
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("archive: channel flag failed for %s: %s", channel_id, exc)
    llm_key = agent.get("llm_key")
    llm_proxy = getattr(request.app.state, "llm_proxy", None)
    if llm_key and llm_proxy:
        try:
            await llm_proxy.delete_agent_key(llm_key)
        except Exception:
            pass

    # 6) Move config entry out of agents into archived_agents. Record the
    #    actual container name (which may be the legacy ``taos-<slug>`` form when
    #    resolved in step 0a) so restore/purge act on the real container rather
    #    than the derived ``taos-agent-<slug>`` name.
    original_snapshot = dict(agent)
    archive_entry = {
        "id": agent_id,
        "archived_at": ts,
        "archived_slug": slug,
        "container_name": container,
        "snapshot_name": snapshot_name,
        "export_path": export_path,
        "archive_dir": f"archive/{archive_subdir}",
        "original": original_snapshot,
    }
    config.agents = [a for a in config.agents if a["name"] != name]
    config.archived_agents.append(archive_entry)
    await save_config_locked(config, config.config_path)

    _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
    if _deploy_tasks is not None:
        _deploy_tasks.pop(slug, None)

    return {
        "status": "archived",
        "name": slug,
        "id": agent_id,
        "archived_at": ts,
        "snapshot_name": snapshot_name,
        "export_path": export_path,
    }

"""Remove an agent: ``archive_agent_fully`` and what only it uses.

``agent_archive`` re-exports it for the routes.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Request

from tinyagentos.agent_db import find_agent
from tinyagentos.agent_names import RESTORE_UNFINISHED, containers_of_others
from tinyagentos.agent_restore_kept import lifecycle_lock
from tinyagentos.config import save_config_locked
from tinyagentos.containers import SNAPSHOT_TIMEOUT_S, kept
from tinyagentos.routes.agent_remove_undo import (
    PENDING,
    as_before_remove,
    mark_unfinished,
    undo_before_revoke,
)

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


def _actor(request: Request) -> str:
    """Who removed the agent: the user id, ``local`` for the host token."""
    if getattr(request.state, "via", None) == "local_token":
        return "local"
    return getattr(request.state, "user_id", None) or "unknown"


async def archive_agent_fully(request: Request, name: str) -> dict:
    """Remove an agent so that it can be restored (see ``_archive_agent``)."""
    async with lifecycle_lock:
        return await _archive_agent(request, name)


async def _archive_agent(request: Request, name: str) -> dict:
    """Remove an agent so that it can be restored.

    The container is stopped and kept. It is archived by an incus snapshot
    (zero-copy on btrfs/ZFS pools, a full copy on dir-backed pools). When the
    container's project refuses snapshots, the stopped container itself is the
    archive: it is marked, kept off at boot, and no project setting is changed.

    Order: find the container (no answer from incus changes nothing), stop it
    and check that it stopped, archive it, revoke the agent's credentials, save
    the settings, then the steps that may fail without harm. A failure before
    the revoke is undone. A failure from the revoke to the save leaves the
    agent stopped and listed as ``failed``; Remove can be repeated.

    Archive target (snapshot archives only):
      - pool: (default): snapshot lives in-pool alongside the container.
      - path:/abs/path — export snapshot tarball to that path.
      - s3://bucket — export + upload (not yet implemented; log + skip).

    Returns ``{"error": ..., "status_code": ...}`` on failure so callers
    can re-raise as JSONResponse.
    """
    import json as _json

    from tinyagentos.containers import (
        candidate_agent_container_names,
        stop_container,
    )

    config = request.app.state.config
    agent = find_agent(config, name)
    if agent is None:
        return {"error": f"Agent '{name}' not found", "status_code": 404}
    slug = agent["name"]

    # 0) Find the container before anything is changed. All naming conventions
    #    (current, legacy ``taos-<slug>``, display-name variants) across ALL
    #    projects, minus containers that belong to another agent.
    others = containers_of_others(config, slug)
    found = await kept.lookup([
        n for n in candidate_agent_container_names(slug, agent.get("display_name"))
        if n not in others
    ])
    if found == kept.UNKNOWN:
        return {
            "error": "The container service does not answer. Nothing was changed.",
            "status_code": 503,
        }

    agent_id = agent.get("id")
    if not agent_id:
        import uuid
        agent_id = uuid.uuid4().hex[:12]
        agent["id"] = agent_id

    ts = _archive_timestamp()
    snapshot_name = f"taos-archive-{ts}"
    data_dir = request.app.state.data_dir
    archive_subdir = f"{slug}-{ts}"
    archive_base = data_dir / "archive" / archive_subdir

    if found == kept.ABSENT:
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
        original_snapshot = as_before_remove(agent)
        archive_entry = {
            "id": agent_id,
            "archived_at": ts,
            "archived_slug": slug,
            "snapshot_name": None,
            "export_path": None,
            "archive_dir": f"archive/{archive_subdir}",
            "archived_by": _actor(request),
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

    # What to go back to. A repeated Remove uses what the first one saved.
    # So does one after a restore that was cut off: autostart is still off then.
    pending = agent.get(PENDING)
    known = pending or agent.get(RESTORE_UNFINISHED)
    autostart_before = (
        known.get("autostart_before") if known else kept.autostart_before(found)
    )
    container = found.name
    keep_container = False
    marked = False

    async def undone(error: str, status_code: int = 500) -> dict:
        # After an earlier revoke there is nothing to go back to: leave the
        # container stopped and marked.
        if not pending:
            error += await undo_before_revoke(
                found, marked=marked, autostart_before=autostart_before,
            )
        return {"error": error, "status_code": status_code}

    export_path: str | None = None
    try:
        # 1) Force-stop, then read the state again: the answer of the stop
        #    command is not the proof.
        try:
            await stop_container(container, force=True)
        except Exception as exc:  # noqa: BLE001
            logger.warning("archive: stop failed for %s: %s", slug, exc)
        after = await kept.lookup([container])
        if not isinstance(after, kept.Found) or after.status != "Stopped":
            return await undone(
                f"archive failed: could not stop {container}. Agent left in live list."
            )

        # 2) Snapshot. Refused by the project: keep the container itself.
        #    A repeated Remove keeps to the kind of archive the first one made,
        #    and so does one after a restore that was cut off: only a kept
        #    container carries its marks and its autostart on.
        try:
            if (
                (pending and pending.get("kept_container"))
                or agent.get(RESTORE_UNFINISHED)
                or kept.ARCHIVE_ID in found.config
            ):
                snap = kept.FORBIDDEN
            else:
                snap = await kept.snapshot_plain(container, found.project, snapshot_name)
        except asyncio.TimeoutError:
            return await undone(
                f"archive failed: snapshot {snapshot_name} on {container} "
                f"did not finish within {SNAPSHOT_TIMEOUT_S}s (dir-backed pools "
                f"copy the full rootfs). Agent left in live list; check "
                f"`incus snapshot list {container}` for a partial taos-archive "
                f"snapshot before retrying.",
                504,
            )
        if snap == kept.FORBIDDEN:
            keep_container = marked = True
            await kept.mark_kept(found, archive_id=agent_id, archived_by=_actor(request))
        elif snap != kept.OK:
            return await undone(
                f"archive failed: could not create snapshot {snapshot_name} "
                f"on {container}: {snap}. "
                f"Agent left in live list. Fix container state and retry."
            )

        # 3) If archive.target is set to something other than "pool:", export
        #    the snapshot as a tarball. "s3://" is logged + skipped (not yet
        #    implemented per pivot doc §10.2).
        archive_target = (config.archive or {}).get("target", "pool:")
        if not keep_container and archive_target and archive_target != "pool:":
            if archive_target.startswith("path:"):
                export_path = await _export_snapshot(
                    Path(archive_target[len("path:"):]) / archive_subdir,
                    container, snapshot_name,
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

    except Exception as exc:  # noqa: BLE001 - every failure here is undone
        logger.warning("archive: failed for %s before the revoke: %s", slug, exc)
        return await undone(f"archive failed: {str(exc) or type(exc).__name__}.")

    # 5) Revoke the agent's key-store key (best effort) and every LLM gateway
    #    key bound to the agent, then 6) move the config entry to
    #    archived_agents and save. From here the agent is not started again: a
    #    failure leaves it listed as failed, and Remove can be repeated.
    position = next((i for i, a in enumerate(config.agents) if a is agent), 0)
    archive_entry = None
    step = "credential revoke"
    try:
        await asyncio.to_thread(_revoke_gateway_keys, request, slug, agent_id)
        step = "shelf grant revoke"
        await _revoke_shelf_grants(request, agent, slug)
        step = "config save"
        # Record the actual container name (which may be the legacy
        # ``taos-<slug>`` form) so restore/purge act on the real container.
        archive_entry = {
            "id": agent_id,
            "archived_at": ts,
            "archived_slug": slug,
            "container_name": container,
            "snapshot_name": None if keep_container else snapshot_name,
            "export_path": export_path,
            "archive_dir": f"archive/{archive_subdir}",
            "archived_by": _actor(request),
            "original": as_before_remove(agent),
        }
        if keep_container:
            archive_entry["kept_container"] = True
            archive_entry["autostart_before"] = autostart_before
        config.agents = [a for a in config.agents if a["name"] != name]
        config.archived_agents.append(archive_entry)
        await save_config_locked(config, config.config_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("archive: %s failed for %s: %s", step, slug, exc)
        # Put back only this agent: others may have been removed meanwhile.
        if not any(a is agent for a in config.agents):
            config.agents.insert(position, agent)
        config.archived_agents = [e for e in config.archived_agents if e is not archive_entry]
        note = await mark_unfinished(
            config, agent, autostart_before=autostart_before, kept_container=keep_container,
        )
        return {"error": f"archive failed: {step} failed: {exc}.{note}", "status_code": 500}

    # 7) What may fail without harm: flag the channel archived with full
    #    metadata, drop the old proxy key and any stale deploy task.
    channel_id = agent.get("chat_channel_id")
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

    _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
    if _deploy_tasks is not None:
        _deploy_tasks.pop(slug, None)

    result = {
        "status": "archived",
        "name": slug,
        "id": agent_id,
        "archived_at": ts,
        "snapshot_name": archive_entry["snapshot_name"],
        "export_path": export_path,
    }
    if keep_container:
        result["kept_container"] = True
    return result


async def _export_snapshot(tarball_dir: Path, container: str, snapshot_name: str) -> str | None:
    """Export the snapshot into *tarball_dir*. A failure only logs: the
    snapshot stays in the pool and no export path is recorded."""
    from tinyagentos.containers import _run as _c_run

    tarball_path = tarball_dir / f"{snapshot_name}.tar.gz"
    try:
        tarball_dir.mkdir(parents=True, exist_ok=True)
        ecode, eout = await _c_run([
            "incus", "export", f"{container}/{snapshot_name}",
            str(tarball_path),
        ], timeout=600)
    except (asyncio.TimeoutError, OSError) as exc:
        ecode, eout = 1, str(exc) or type(exc).__name__
    if ecode != 0:
        logger.warning(
            "archive: incus export failed for %s/%s: %s — "
            "snapshot still in-pool, export path not recorded",
            container, snapshot_name, eout,
        )
        return None
    logger.info("archive: exported snapshot to %s", tarball_path)
    return str(tarball_path)

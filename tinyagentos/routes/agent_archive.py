"""Agent-archive lifecycle helpers extracted from agents.py.

Contains the shared archive/restore/purge logic used by the agent route
handlers in agents.py. Route decorators and thin wrappers remain in
agents.py; only the business logic lives here.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from fastapi import Request

from tinyagentos.agent_names import (  # noqa: F401 - re-exported for the routes
    RESTORE_NAME,
    holds_container,
    names_held_by_archive,
)
from tinyagentos.config import release_agent_slug, reserve_agent_slug, save_config_locked
from tinyagentos.routes.agent_remove import (  # noqa: F401 - re-exported for the routes
    _revoke_gateway_keys,
    archive_agent_fully,
)
from tinyagentos.routes.agent_restore_kept import (
    NEVER_HAD_A_CONTAINER,
    RestoreUndo,
    check_kept_container,
    current_container,
    finish_kept,
)

logger = logging.getLogger(__name__)

# Serializes restores from the archive-entry lookup through the config
# publication. Without it two restores (of one archive, or of two archives
# wanting the same slug) both pass the lookup and unique_agent_slug, both mint
# a local token for the same name (the second revoking the first) and both
# append the agent. Per-process: it does not span controller workers.
_restore_lock = asyncio.Lock()


def _safe_archive_base(data_dir: Path, entry: dict) -> Path | None:
    """Return resolved archive base path only if it is strictly inside data_dir/archive.

    Returns None and logs a warning when archive_dir is missing, empty, absolute,
    contains path traversal (..), or resolves outside the archive root.
    """
    archive_dir = entry.get("archive_dir", "")
    archive_id = entry.get("id", "unknown")
    if not archive_dir or not isinstance(archive_dir, str):
        logger.warning("purge/restore: archive entry %s has missing or empty archive_dir", archive_id)
        return None
    # Reject absolute paths (pathlib drops left side for absolute right side)
    if Path(archive_dir).is_absolute():
        logger.warning("purge/restore: archive entry %s has absolute archive_dir: %s", archive_id, archive_dir)
        return None
    archive_root = (data_dir / "archive").resolve()
    candidate = (data_dir / archive_dir).resolve()
    # Must be strictly inside archive_root (not equal, and is_relative_to)
    try:
        if not candidate.is_relative_to(archive_root) or candidate == archive_root:
            logger.warning(
                "purge/restore: archive entry %s archive_dir %s escapes archive root",
                archive_id, archive_dir,
            )
            return None
    except Exception:
        logger.warning(
            "purge/restore: archive entry %s archive_dir %s caused resolution error",
            archive_id, archive_dir,
        )
        return None
    return candidate


async def restore_archived(request: Request, archive_id: str):
    async with _restore_lock:
        return await _restore_archived(request, archive_id)


async def _restore_archived(request: Request, archive_id: str):
    import json as _json

    from tinyagentos.containers import (
        exec_in_container,
        rename_container,
        set_env,
        snapshot_restore,
        start_container,
    )

    config = request.app.state.config
    entry = next((a for a in config.archived_agents if a.get("id") == archive_id), None)
    if entry is None:
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": f"Archived agent '{archive_id}' not found"}, status_code=404)

    original = entry.get("original", {}) or {}
    desired_slug = entry.get("archived_slug") or original.get("name")
    if not desired_slug:
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": "Archive entry is corrupted (no slug)"}, status_code=500)

    snapshot_name = entry.get("snapshot_name")
    kept_container = bool(entry.get("kept_container"))
    if not snapshot_name and not kept_container:
        from fastapi.responses import JSONResponse
        # ``archive_container`` is the pre-snapshot legacy format; anything
        # else without a snapshot never had a container at all.
        if not entry.get("archive_container"):
            return JSONResponse({"error": NEVER_HAD_A_CONTAINER}, status_code=409)
        return JSONResponse(
            {"error": "Archive entry has no snapshot_name — created with legacy archive path"},
            status_code=500,
        )

    # The container name is whatever was archived. Prefer the recorded
    # ``container_name`` (set by the archive path, and may be the legacy
    # ``taos-<slug>`` form); fall back to the derived name for entries written
    # before that field existed.
    recorded = entry.get("container_name") or f"taos-agent-{desired_slug}"
    container = await current_container(entry, recorded)

    # Reserve a unique slug for this restore path. This prevents concurrent
    # deploy/import/restore paths from picking the same name.
    try:
        final_slug = await reserve_agent_slug(config, desired_slug, own_entry_id=archive_id)
    except ValueError:
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": "Could not resolve restore slug"}, status_code=500)

    try:
        data_dir = request.app.state.data_dir
        archive_base = _safe_archive_base(data_dir, entry)

        # 1) Restore snapshot. Container must be stopped (archive left it
        #    stopped). A kept container is only checked: it IS the archive.
        if kept_container:
            _found, refusal = await check_kept_container(entry, container)
            if refusal is not None:
                return refusal
            snap_result = {"success": True}
        else:
            snap_result = await snapshot_restore(container, snapshot_name)
        if not snap_result.get("success"):
            out = (snap_result.get("output") or "").strip()
            from fastapi.responses import JSONResponse
            return JSONResponse(
                {
                    "error": (
                        f"restore failed: snapshot_restore {container}/{snapshot_name} "
                        f"failed: {out or 'unknown error'}"
                    ),
                },
                status_code=500,
            )

        # From here to the publication of the config entry every failure takes
        # back what was done and keeps the archive entry (``undo``).
        undo = RestoreUndo(config, entry, container)
        llm_proxy = getattr(request.app.state, "llm_proxy", None)
        new_key = None

        async def revoke_new_credentials() -> None:
            await asyncio.to_thread(_revoke_gateway_keys, request, final_slug, archive_id)
            if new_key is not None:
                await llm_proxy.delete_agent_key(new_key)

        # 1b) Re-mint the per-agent local token under the restored name before the
        #     container starts. The archived token is bound to the old name, which
        #     a later deploy may now hold (and whose mint revoked it). Bind the
        #     new token to the original registry_canonical_id so a surviving token
        #     cannot fence onto a later agent that reuses the same name. Done
        #     before the rename (the env is instance config, which a rename keeps)
        #     so a failure leaves the container stopped under the name the archive
        #     entry records, and the restore can be retried.
        restored_canonical_id = original.get("registry_canonical_id")
        try:
            from tinyagentos.auth import AuthManager
            local_token = await asyncio.to_thread(
                AuthManager(request.app.state.data_dir).mint_agent_local_token,
                final_slug,
                canonical_id=restored_canonical_id,
            )
            undo.revoke = revoke_new_credentials
            env_result = await set_env(container, "TAOS_LOCAL_TOKEN", local_token)
            if not env_result.get("success"):
                raise RuntimeError(
                    f"set_env TAOS_LOCAL_TOKEN failed: {env_result.get('output') or 'unknown error'}"
                )
        except Exception as exc:  # noqa: BLE001
            return await undo.fail(f"restore failed: local token re-mint failed: {exc}")

        # 2) Rename if the slug changed (collision resolution). A failed rename
        #    stops the restore: the record must not name a missing container.
        rename_ok = True
        target_container = container
        if final_slug != desired_slug or container != recorded:
            target_container = f"taos-agent-{final_slug}"
        if target_container != container:
            # Saved first: when this restore is interrupted after the rename,
            # the next one (or Purge) still finds the container.
            entry[RESTORE_NAME] = target_container
            try:
                await save_config_locked(config, config.config_path)
            except Exception as exc:  # noqa: BLE001
                return await undo.fail(f"restore failed: config save failed: {exc}")
            try:
                rename_result = await rename_container(container, target_container)
                failure = None if rename_result.get("success") else rename_result.get("output")
            except Exception as exc:  # noqa: BLE001
                failure = str(exc) or type(exc).__name__
            if failure is not None:
                return await undo.fail(
                    f"restore failed: could not rename {container} to "
                    f"{target_container}: {failure}"
                )
            undo.name = target_container

        # 4) Mint a new key in the local key store.
        if llm_proxy:
            # Scoped to the models the agent had when archived (the default alias
            # when it had none), as a deploy would scope it.
            restore_models = [
                m for m in [original.get("model"), *(original.get("fallback_models") or [])] if m
            ]
            try:
                new_key = await llm_proxy.create_agent_key(final_slug, models=restore_models or None)
            except Exception:
                pass

        # 8) Move config entry from archived_agents back to agents BEFORE
        #    starting the container. The restored agent's local token is bound
        #    to the canonical id, so the middleware looks up the CURRENT config
        #    entry for a canonical-bound token: without this entry the bridge's
        #    bootstrap request answers 401 and fetch_bootstrap does not retry.
        restored = dict(original)
        restored["name"] = final_slug
        # An agent that was half made comes back as it was, and is not started.
        was_failed = original.get("status") == "failed"
        restored["status"] = "failed" if was_failed else "stopped"
        restored["host"] = ""
        if new_key is not None:
            restored["llm_key"] = new_key

        config.agents.append(restored)
        config.archived_agents = [a for a in config.archived_agents if a.get("id") != archive_id]
        try:
            await save_config_locked(config, config.config_path)
        except Exception as exc:  # noqa: BLE001
            # Take back only this agent: others may have changed meanwhile.
            config.agents = [a for a in config.agents if a is not restored]
            if not any(a is entry for a in config.archived_agents):
                config.archived_agents.append(entry)
            return await undo.fail(f"restore failed: config save failed: {exc}")

        # 8b) Only now does a kept container give up its marks and get its
        #     autostart back. Interrupted before the save, it is still a
        #     complete archive and Restore can be run again.
        warning = await finish_kept(target_container, entry) if kept_container else None

        # 3) Start container.
        if not was_failed:
            try:
                start_result = await start_container(target_container)
                if not start_result.get("success"):
                    logger.warning(
                        "restore: start_container failed for %s: %s",
                        target_container, start_result.get("output", ""),
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning("restore: start_container failed for %s: %s", target_container, exc)

        # 5) Update openclaw env in the restored container with the new key.
        #    Uses incus config set environment.OPENAI_API_KEY=<new> so the
        #    value persists in the container's config and does not require a
        #    bind-mounted file. Also restart openclaw.service if present.
        if new_key is not None:
            try:
                # LITELLM_API_KEY first: the framework units read that name.
                await set_env(target_container, "LITELLM_API_KEY", new_key)
                env_result = await set_env(target_container, "OPENAI_API_KEY", new_key)
                if not env_result.get("success"):
                    logger.warning(
                        "restore: set_env OPENAI_API_KEY failed for %s: %s",
                        target_container, env_result.get("output", ""),
                    )
                else:
                    # Best-effort: restart openclaw.service if it is present.
                    try:
                        await exec_in_container(
                            target_container,
                            ["systemctl", "restart", "openclaw.service"],
                            timeout=30,
                        )
                    except Exception:
                        pass
            except Exception as exc:  # noqa: BLE001
                logger.warning("restore: env key update failed for %s: %s", target_container, exc)

        # 6) Re-import chat-export.jsonl from the archive path if present.
        try:
            if archive_base is not None:
                chat_export_file = archive_base / "chat" / "chat-export.jsonl"
                if chat_export_file.exists():
                    msg_store = request.app.state.chat_messages
                    imported = 0
                    try:
                        with chat_export_file.open("r", encoding="utf-8") as fh:
                            for raw_line in fh:
                                raw_line = raw_line.strip()
                                if not raw_line:
                                    continue
                                try:
                                    msg = _json.loads(raw_line)
                                    await msg_store.ensure_message(msg)
                                    imported += 1
                                except Exception as line_exc:  # noqa: BLE001
                                    logger.warning("restore: bad export line, skipping: %s", line_exc)
                        logger.info("restore: re-imported %d messages from chat-export", imported)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("restore: chat-export read failed for %s: %s", final_slug, exc)
        except Exception as exc:  # noqa: BLE001
            logger.warning("restore: chat re-import outer failed: %s", exc)

        # 7) Unflag all channels where archived_agent_id matches this archive entry.
        agent_id_to_unflag = entry.get("id")
        try:
            ch_store = request.app.state.chat_channels
            channel_id = original.get("chat_channel_id")
            if channel_id:
                await ch_store.set_settings(channel_id, {"archived": False})
            all_channels = await ch_store.list_channels(archived=True)
            for ch in all_channels:
                ch_settings = ch.get("settings") or {}
                if ch_settings.get("archived_agent_id") == agent_id_to_unflag:
                    await ch_store.set_settings(ch["id"], {"archived": False})
        except Exception as exc:  # noqa: BLE001
            logger.warning("restore: channel unflag failed: %s", exc)

        _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
        if _deploy_tasks is not None:
            _deploy_tasks.pop(final_slug, None)

        result = {
            "status": "restored",
            "id": archive_id,
            "name": final_slug,
            "display_name": restored.get("display_name", final_slug),
            "container_renamed": rename_ok,
            "new_llm_key": new_key is not None,
        }
        if warning:
            result["warning"] = warning
        return result
    finally:
        # Release the reservation once the entry is appended (or the restore
        # failed before config mutation) so a later deploy can reuse the name.
        # If we already released on the save-failure path, release_agent_slug
        # is idempotent for an unreserved slug.
        release_agent_slug(final_slug)


async def purge_archived(request: Request, archive_id: str):
    """True permanent deletion: destroys the archived container (and all its
    snapshots) via ``incus delete --force``, wipes any exported tarball,
    deletes chat channels and messages, and drops the config entry.
    Irreversible.
    """
    import shutil

    from tinyagentos.containers import destroy_container

    config = request.app.state.config
    entry = next((a for a in config.archived_agents if a.get("id") == archive_id), None)
    if entry is None:
        from fastapi.responses import JSONResponse
        return JSONResponse({"error": f"Archived agent '{archive_id}' not found"}, status_code=404)

    archived_slug = entry.get("archived_slug") or (entry.get("original") or {}).get("name") or ""
    # Derive a name only for an entry that has a container: an entry that never
    # had one must not destroy the container a later agent of that name owns.
    has_container = holds_container(entry) or bool(entry.get("archive_container"))
    container_name = entry.get("container_name") or (
        f"taos-agent-{archived_slug}" if archived_slug and has_container else ""
    )
    data_dir = request.app.state.data_dir
    archive_base = _safe_archive_base(data_dir, entry)

    # 1) Destroy container (destroys all snapshots too in incus).
    #    "not found" is fine — container may already be gone.
    if container_name:
        container_name = await current_container(entry, container_name)
        try:
            await destroy_container(container_name)
        except Exception:
            pass

    # 2) Wipe exported archive tarball path if one was recorded.
    export_path = entry.get("export_path")
    if export_path:
        import os as _os
        try:
            if _os.path.isdir(export_path):
                shutil.rmtree(export_path, ignore_errors=True)
            elif _os.path.isfile(export_path):
                _os.unlink(export_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("purge: export path cleanup failed %s: %s", export_path, exc)

    # 3) Wipe archive dir (chat-export + any other host-side state).
    if archive_base is not None and archive_base.exists():
        try:
            shutil.rmtree(archive_base, ignore_errors=True)
        except Exception:
            pass

    # 4) Delete messages + channels for every DM channel belonging to this agent.
    archive_id_for_purge = entry.get("id")
    try:
        ch_store = request.app.state.chat_channels
        msg_store = request.app.state.chat_messages
        channels_to_purge: list[str] = []
        channel_id = (entry.get("original") or {}).get("chat_channel_id")
        if channel_id:
            channels_to_purge.append(channel_id)
        try:
            archived_channels = await ch_store.list_channels(archived=True)
            for ch in archived_channels:
                ch_settings = ch.get("settings") or {}
                if (
                    ch_settings.get("archived_agent_id") == archive_id_for_purge
                    and ch["id"] not in channels_to_purge
                ):
                    channels_to_purge.append(ch["id"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("purge: channel scan failed: %s", exc)

        for cid in channels_to_purge:
            try:
                await msg_store.delete_channel_messages(cid)
            except Exception as exc:  # noqa: BLE001
                logger.warning("purge: delete messages for channel %s failed: %s", cid, exc)
            try:
                await ch_store.delete_channel(cid)
            except Exception as exc:  # noqa: BLE001
                logger.warning("purge: delete channel %s failed: %s", cid, exc)
    except Exception as exc:  # noqa: BLE001
        logger.warning("purge: channel/message cleanup failed: %s", exc)

    # 5) Revoke the purged agent's local token, unless a live agent has since
    #    taken the name (its deploy already revoked the old token).
    #    A failed revoke keeps the archived entry so the purge can be retried
    #    (destroy and the archive-dir wipe both tolerate a second run).
    original_name = (entry.get("original") or {}).get("name") or ""
    if original_name and not any(a.get("name") == original_name for a in config.agents):
        try:
            from tinyagentos.auth import AuthManager
            await asyncio.to_thread(
                AuthManager(data_dir).unbind_local_token_agent, original_name
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("purge: local token revoke failed for %s: %s", original_name, exc)
            from fastapi.responses import JSONResponse
            return JSONResponse(
                {"error": f"purge failed: local token revoke failed: {exc}"},
                status_code=500,
            )

    # 6) Drop archived_agents entry.
    config.archived_agents = [a for a in config.archived_agents if a.get("id") != archive_id]
    await save_config_locked(config, config.config_path)

    # 5a) Revoke the agent's local-token binding so the old token no longer
    # validates as an admin credential. Skip when a live agent holds the
    # slug: it is free again once the agent is archived, so a redeployed
    # agent may have taken it, and that live agent's token must survive.
    if archived_slug:
        if any(a.get("name") == archived_slug for a in config.agents):
            logger.info(
                "purge: slug %s in use by a live agent, "
                "skipping local token unbind",
                archived_slug,
            )
        else:
            try:
                await asyncio.to_thread(
                    request.app.state.auth.unbind_local_token_agent, archived_slug
                )
            except Exception as exc:  # noqa: BLE001 - best-effort revocation
                logger.warning(
                    "purge: unbind local token for %s failed: %s",
                    archived_slug, exc,
                )

    _deploy_tasks = getattr(request.app.state, "deploy_tasks", None)
    if _deploy_tasks is not None:
        if not any(a.get("name") == original_name for a in config.agents):
            _deploy_tasks.pop(original_name, None)

    return {"status": "purged", "id": archive_id}

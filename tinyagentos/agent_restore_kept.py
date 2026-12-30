"""Parts of Restore that do not answer a request: the kept container, a restore
that failed and one that was cut off."""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from fastapi.responses import JSONResponse

from tinyagentos.agent_credentials import bring_up, restore_start
from tinyagentos.agent_names import REMOVE_PENDING, RESTORE_NAME, RESTORE_UNFINISHED
from tinyagentos.config import save_config_locked
from tinyagentos.containers import kept

logger = logging.getLogger(__name__)

# Remove, Restore and Purge take turns, each from its first look at the records
# to its last step (the start of the container included). Otherwise two restores
# take one name, a Purge destroys what is just coming back, or a Restore starts
# what a Remove has just archived. Per process: it does not span workers.
lifecycle_lock = asyncio.Lock()

NO_ANSWER = "The container service does not answer. Nothing was changed."
NEVER_HAD_A_CONTAINER = "This agent never had a container. Create it again."
NOT_THE_ARCHIVE = (
    "The kept container of this agent is missing, running or belongs to another "
    "archive. Nothing was restored."
)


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


async def check_kept_container(entry: dict, container: str):
    """``(found, None)`` when *container* is the stopped archive of *entry*,
    else ``(None, response)``. The archive entry is left as it is."""
    found = await kept.lookup([container])
    if found == kept.UNKNOWN:
        return None, JSONResponse({"error": NO_ANSWER}, status_code=503)
    if (
        not isinstance(found, kept.Found)
        or found.status != "Stopped"
        or found.config.get(kept.ARCHIVE_ID) != entry.get("id")
    ):
        return None, JSONResponse({"error": NOT_THE_ARCHIVE}, status_code=409)
    return found, None


async def current_container(entry: dict, recorded: str) -> str:
    """The name the entry's container has now.

    A restore that was interrupted after its rename leaves the container under
    the name saved in ``restore_name``. *recorded* wins unless it is not there
    (or, for a kept container, is not this archive).
    """
    renamed = entry.get(RESTORE_NAME)
    if not renamed or renamed == recorded:
        return recorded
    for name in (recorded, renamed):
        found = await kept.lookup([name])
        if isinstance(found, kept.Found) and (
            not entry.get("kept_container")
            or found.config.get(kept.ARCHIVE_ID) == entry.get("id")
        ):
            return name
    return recorded


def cut_off_kept(agent: dict) -> dict | None:
    """The record of an unfinished restore whose container WAS the archive: it
    may still carry the archive marks and have its autostart off. Records from
    before snapshots had one too do not name their kind; those were all kept."""
    record = agent.get(RESTORE_UNFINISHED)
    return record if record and record.get("kept_container", True) else None


async def finish_restore(state, config, agent: dict, container: str) -> str | None:
    """All that is left once the live *agent* is saved: take the marks off its
    container, put its autostart back, start it, bring its chat back.

    The ``restore_unfinished`` record goes last, so a taOS that is stopped
    anywhere in here does it again at its next start; every step may be
    repeated. Returns what could not be done, for the answer.
    """
    record = agent[RESTORE_UNFINISHED]
    marks_left = not_started = no_credentials = no_chat = None
    if cut_off_kept(agent):
        try:
            await kept.unmark_kept(container, autostart_before=record.get("autostart_before"))
            record["kept_container"] = False  # nothing of the archive is on it now
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            logger.error("restore: could not remove the archive marks of %s: %s", container, exc)
            marks_left = (
                "The agent is restored, but its container could not be fully reset "
                "and may stay off after a restart of the machine. taOS tries again "
                f"at its next start: {exc}"
            )
    # Half made agents come back as they were. "started" is only there when
    # another step is left: by the next start the owner may have switched it off.
    if agent.get("status") != "failed":
        async with restore_start(record):
            started_now = not record.get("started") and await _start(container)
            if started_now:
                record["started"] = True
        if started_now:
            no_credentials = await bring_up(agent, container)
        elif not record.get("started"):
            not_started = (
                "The agent is restored, but could not be started. Start it, or "
                "taOS tries again at its next start."
            )
    if not await _bring_chat_back(state, agent, record):
        no_chat = "Its chat could not be brought back yet. taOS tries again at its next start."
    if not (marks_left or not_started or no_chat):
        del agent[RESTORE_UNFINISHED]
    try:
        await save_config_locked(config, config.config_path)
    except Exception as exc:  # noqa: BLE001 - done again at the next start, without harm
        logger.warning("restore: could not save that %s is finished: %s", container, exc)
    return " ".join(filter(None, (marks_left, not_started, no_credentials, no_chat))) or None


async def _start(container: str) -> bool:
    from tinyagentos.containers import start_container

    try:
        result = await start_container(container)
        if result.get("success"):
            return True
        logger.warning("restore: start_container failed for %s: %s", container, result.get("output", ""))
    except Exception as exc:  # noqa: BLE001
        logger.warning("restore: start_container failed for %s: %s", container, exc)
    # "Already running" is an error to incus, not to us.
    found = await kept.lookup([container])
    return isinstance(found, kept.Found) and found.status == "Running"


async def _bring_chat_back(state, agent: dict, record: dict) -> bool:
    """Import the messages the archive holds and take its channels out of it.

    ``False`` when a store or the disk failed, so that it is tried again. A line
    of the export that is no message is passed by: it never becomes one.
    """
    done = True
    try:
        base = _safe_archive_base(
            state.data_dir, {"id": record.get("archive_id"), "archive_dir": record.get("archive_dir")},
        ) if record.get("archive_dir") else None
        export = base / "chat" / "chat-export.jsonl" if base is not None else None
        if export is not None and export.exists():
            imported = 0
            with export.open("r", encoding="utf-8") as fh:
                for line in filter(None, map(str.strip, fh)):
                    try:
                        await state.chat_messages.ensure_message(json.loads(line))
                        imported += 1
                    except (ValueError, KeyError, TypeError, AttributeError) as exc:
                        logger.warning("restore: bad export line, skipping: %s", exc)
            logger.info("restore: re-imported %d messages from chat-export", imported)
    except Exception as exc:  # noqa: BLE001
        done = False
        logger.warning("restore: chat import failed for %s: %s", agent.get("name"), exc)
    try:
        channels = state.chat_channels
        if agent.get("chat_channel_id"):
            await channels.set_settings(agent["chat_channel_id"], {"archived": False})
        for channel in await channels.list_channels(archived=True):
            if (channel.get("settings") or {}).get("archived_agent_id") == record.get("archive_id"):
                await channels.set_settings(channel["id"], {"archived": False})
    except Exception as exc:  # noqa: BLE001
        done = False
        logger.warning("restore: channel unflag failed: %s", exc)
    return done


async def finish_interrupted_restores(state, config) -> list[str]:
    """At start: finish restores that ended after the agent was saved as live.

    Returns the names of the agents that are finished now. A container that
    another archive has marked since is left alone, and so is an agent whose
    Remove has begun.
    """
    done = []
    async with lifecycle_lock:
        for agent in [a for a in config.agents if a.get(RESTORE_UNFINISHED) and not a.get(REMOVE_PENDING)]:
            # The recorded name first: it can come from the agent's display name.
            recorded = agent[RESTORE_UNFINISHED].get("container_name")
            found = await kept.lookup(
                [recorded] if recorded else [f"taos-agent-{agent['name']}", f"taos-{agent['name']}"]
            )
            if not isinstance(found, kept.Found):
                continue
            mark = found.config.get(kept.ARCHIVE_ID)
            if mark and mark != agent[RESTORE_UNFINISHED].get("archive_id"):
                continue
            await finish_restore(state, config, agent, found.name)
            if RESTORE_UNFINISHED not in agent:
                done.append(agent["name"])
        await _heal_stopped(config)
    if done:
        logger.info("restore: finished at startup for %s", ", ".join(done))
    return done


async def _heal_stopped(config) -> None:
    """Until 1.0.0-beta.64 a restored agent stayed ``stopped`` for good."""
    healed = False
    for agent in [a for a in config.agents if a.get("status") == "stopped"]:
        found = await kept.lookup([f"taos-agent-{agent['name']}"])
        if isinstance(found, kept.Found) and found.status == "Running":
            healed = await bring_up(agent, found.name) is None or healed
    if healed:
        await save_config_locked(config, config.config_path)


class RestoreUndo:
    """What to take back while the entry has not yet left the archive.

    The archive marks are not part of it: they stay on until the settings that
    list the agent as live are saved.
    """

    def __init__(self, config, entry: dict, container: str):
        self.config = config
        self.entry = entry
        self.original_name = container
        self.name = container  # the container's current name
        self.revoke = None  # takes back the credentials minted for the restore

    async def fail(self, error: str, status_code: int = 500) -> JSONResponse:
        """Put the container name back, then answer *error*."""
        from tinyagentos.containers import rename_container

        if self.name != self.original_name:
            try:
                result = await rename_container(self.name, self.original_name)
                failure = None if result.get("success") else result.get("output")
            except Exception as exc:  # noqa: BLE001
                failure = str(exc) or type(exc).__name__
            if failure is not None:
                # The record must name the container that exists.
                self.entry["container_name"] = self.name
                error += f" The container is now called {self.name}: {failure}."
                try:
                    await save_config_locked(self.config, self.config.config_path)
                except Exception as exc:  # noqa: BLE001
                    logger.error("restore: could not record the container name: %s", exc)
                    error += f" The settings file could not be written: {exc}."
        if self.revoke is not None:
            try:
                await self.revoke()
            except Exception as exc:  # noqa: BLE001
                logger.warning("restore: could not revoke the new credentials: %s", exc)
        logger.warning("%s", error)
        return JSONResponse({"error": error}, status_code=status_code)

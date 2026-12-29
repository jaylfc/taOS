"""Restore of a kept container, and taking back a restore that failed."""
from __future__ import annotations

import logging

from fastapi.responses import JSONResponse

from tinyagentos.agent_names import RESTORE_NAME
from tinyagentos.config import save_config_locked
from tinyagentos.containers import kept

logger = logging.getLogger(__name__)

NO_ANSWER = "The container service does not answer. Nothing was changed."
NEVER_HAD_A_CONTAINER = "This agent never had a container. Create it again."
NOT_THE_ARCHIVE = (
    "The kept container of this agent is missing, running or belongs to another "
    "archive. Nothing was restored."
)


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


async def finish_kept(container: str, entry: dict) -> str | None:
    """Take the marks off a container whose agent is live again and put its
    autostart back. Returns what could not be done, for the answer."""
    try:
        await kept.unmark_kept(container, autostart_before=entry.get("autostart_before"))
    except Exception as exc:  # noqa: BLE001 - reported to the caller
        logger.error("restore: could not remove the archive marks of %s: %s", container, exc)
        return (
            "The agent is restored, but its container could not be fully reset "
            f"and may stay off after a restart of the machine: {exc}"
        )
    return None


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

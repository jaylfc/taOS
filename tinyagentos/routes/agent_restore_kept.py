"""Restore of a kept container, and taking back a restore that failed."""
from __future__ import annotations

import logging

from fastapi.responses import JSONResponse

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


class RestoreUndo:
    """What to take back while the entry has not yet left the archive."""

    def __init__(self, config, entry: dict, container: str):
        self.config = config
        self.entry = entry
        self.original_name = container
        self.name = container  # the container's current name
        self.marks: dict = {}  # set once the marks may have been removed
        self.project = ""
        self.revoke = None  # takes back the credentials minted for the restore

    def will_unmark(self, found: kept.Found) -> None:
        self.project = found.project
        self.marks = {
            key: found.config[key]
            for key in (*kept.MARKS, kept.AUTOSTART) if key in found.config
        }

    async def fail(self, error: str, status_code: int = 500) -> JSONResponse:
        """Put the marks and the container name back, then answer *error*."""
        from tinyagentos.containers import rename_container

        if self.marks:
            try:
                await kept.set_values(self.name, self.project, self.marks)
            except Exception as exc:  # noqa: BLE001 - reported to the caller
                logger.error("restore: could not put the marks back on %s: %s", self.name, exc)
                error += f" The archive marks could not be put back: {exc}."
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

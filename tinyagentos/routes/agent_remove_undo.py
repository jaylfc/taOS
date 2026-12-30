"""What a Remove that did not finish leaves behind.

Before the credentials are revoked the change is undone. From the first revoke
on the agent is left stopped, listed as ``failed``, and Remove can be repeated.
"""
from __future__ import annotations

import logging

from tinyagentos.agent_names import REMOVE_PENDING, RESTORE_UNFINISHED
from tinyagentos.config import save_config_locked
from tinyagentos.containers import kept

logger = logging.getLogger(__name__)

UNFINISHED_REASON = "Removing did not finish. Try Remove again."
# Kept on the failed record so a repeated Remove archives the agent as it was
# before the first attempt.
PENDING = REMOVE_PENDING


def as_before_remove(agent: dict) -> dict:
    """A copy of *agent* with the status it had before the first Remove."""
    original = dict(agent)
    original.pop(RESTORE_UNFINISHED, None)
    pending = original.pop(PENDING, None)
    if pending:
        for key in ("status", "status_reason"):
            if pending[key] is None:
                original.pop(key, None)
            else:
                original[key] = pending[key]
    return original


async def undo_before_revoke(
    found: kept.Found, *, marked: bool, autostart_before: str | None,
) -> str:
    """Put the container back as it was. Returns what to add to the error.

    ``found`` is the state from before the Remove.
    """
    from tinyagentos.containers import start_container

    notes = ""
    if marked:
        try:
            await kept.unmark_kept(found.name, autostart_before=autostart_before)
        except Exception as exc:  # noqa: BLE001 - reported to the caller
            logger.warning("remove: could not take back the marks on %s: %s", found.name, exc)
            notes += f" Its archive marks could not be taken back: {exc}."
    if found.status not in ("Running", "Frozen"):
        return notes
    now = await kept.lookup([found.name])
    status = now.status if isinstance(now, kept.Found) else None
    if found.status == "Frozen":
        if status != "Frozen":
            notes += " The agent was paused and has been left stopped."
        return notes
    if status == "Running":
        return notes
    try:
        result = await start_container(found.name)
        error = None if result.get("success") else result.get("output")
    except Exception as exc:  # noqa: BLE001 - reported to the caller
        error = str(exc) or type(exc).__name__
    if error is not None:
        logger.warning("remove: could not start %s again: %s", found.name, error)
        notes += f" The agent could not be started again: {(error or '').strip()}."
    return notes


async def mark_unfinished(
    config, agent: dict, *, autostart_before: str | None, kept_container: bool,
) -> str:
    """Record on the live agent that Remove did not finish, and save.

    Returns what to add to the error when the settings file cannot be written;
    the record then stays in memory.
    """
    agent.setdefault(PENDING, {
        "status": agent.get("status"),
        "status_reason": agent.get("status_reason"),
        "autostart_before": autostart_before,
    })
    # Once the container is marked, a repeated Remove keeps to that archive.
    if kept_container:
        agent[PENDING]["kept_container"] = True
    # This removal has the marks and the autostart now. The next start must not
    # finish an earlier restore over it.
    agent.pop(RESTORE_UNFINISHED, None)
    agent["status"] = "failed"
    agent["status_reason"] = UNFINISHED_REASON
    try:
        await save_config_locked(config, config.config_path)
    except Exception as exc:  # noqa: BLE001 - reported to the caller
        logger.error("remove: could not record the unfinished removal: %s", exc)
        return f" The settings file could not be written: {exc}."
    return ""

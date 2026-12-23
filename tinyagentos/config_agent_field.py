"""Change one field of one agent record and persist it as a single step.

``save_config_locked`` only serialises the write: its callers mutate the record
first, so a failed write leaves memory ahead of disk. This helper writes the
file first (off the event loop) and changes the live record only once the file
holds the new value, all under one hold of the config lock.
"""
from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio

from tinyagentos import atomic_io
from tinyagentos import config as config_mod
from tinyagentos.agent_db import find_agent


async def set_agent_field_durably(
    current_config: Callable[[], config_mod.AppConfig],
    agent_name: str,
    key: str,
    value: Any,
) -> bool:
    """Set ``agent[key] = value`` and write config.yaml; False if no such agent.

    *current_config* is called once the lock is held: a save that was queued
    before this one may have put another config object in place.

    A write that fails raises. The live record gets the new value only if the
    file is seen to hold it, as when the directory fsync after the rename
    fails; otherwise, also when the file cannot be read back, it keeps the old.
    """
    # The lock is not reentrant: do not call save_config_locked in here.
    async with config_mod._config_lock:
        config = current_config()
        path = config.config_path
        agent = find_agent(config, agent_name)
        if agent is None:
            return False
        changed = {**agent, key: value}
        # Serialised on the loop, so no other request can change the config
        # halfway through; only the file write goes to a thread.
        text = config_mod.config_yaml(
            dataclasses.replace(
                config, agents=[changed if a is agent else a for a in config.agents]
            )
        )
        write = asyncio.ensure_future(
            asyncio.to_thread(atomic_io.atomic_write_text, path, text)
        )
        try:
            await asyncio.shield(write)
        except asyncio.CancelledError:
            # The thread cannot be stopped: hold the lock until it ends.
            # The anyio shield matters: a request's cancel scope would
            # otherwise cancel this wait again at once.
            with anyio.CancelScope(shield=True):
                await asyncio.wait({write})
            if write.exception() is None or _file_holds(path, text):
                agent[key] = value
            raise
        except Exception:
            if _file_holds(path, text):
                agent[key] = value
            raise
        agent[key] = value
        return True


def _file_holds(path: Path, text: str) -> bool:
    try:
        return Path(path).read_text(encoding="utf-8") == text
    except OSError:
        return False

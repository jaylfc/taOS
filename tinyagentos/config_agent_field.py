"""Change one field of one agent record and persist it as a single step.

``save_config_locked`` only serialises the write: its callers mutate the record
first, so a failed write leaves memory ahead of disk. This helper does the
change, the durable write (off the event loop) and, on failure, the restore
under one hold of the config lock.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import anyio

from tinyagentos import atomic_io
from tinyagentos import config as config_mod
from tinyagentos.agent_db import find_agent

_ABSENT = object()


async def set_agent_field_durably(
    config: config_mod.AppConfig, path: Path, agent_name: str, key: str, value: Any
) -> bool:
    """Set ``agent[key] = value`` and write config.yaml; False if no such agent.

    A write that fails raises. Memory then matches the file: the old value (or
    no key) if the file was not replaced, the new value if it was, as when the
    directory fsync after the rename fails.
    """
    # The lock is not reentrant: do not call save_config_locked in here.
    async with config_mod._config_lock:
        agent = find_agent(config, agent_name)
        if agent is None:
            return False
        old = agent.get(key, _ABSENT)
        agent[key] = value
        text = None
        try:
            # Serialised on the loop, so no other request can change the
            # config halfway through; only the file write goes to a thread.
            text = config_mod.config_yaml(config)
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
                if write.exception() is not None:
                    _restore_unless_written(path, text, agent, key, old)
                raise
        except Exception:
            _restore_unless_written(path, text, agent, key, old)
            raise
        return True


def _restore_unless_written(
    path: Path, text: str | None, agent: dict, key: str, old: Any
) -> None:
    """Put the old value back unless the file already holds *text*."""
    try:
        if text is not None and Path(path).read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    if old is _ABSENT:
        agent.pop(key, None)
    else:
        agent[key] = old

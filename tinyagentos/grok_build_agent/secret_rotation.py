"""Rotate an XAI_API_KEY secret into the Grok Build agents that hold it."""
from __future__ import annotations

import asyncio
import logging
import weakref

from tinyagentos.containers import exec_in_container, push_file
from tinyagentos.grok_build_agent.credentials import clear_grok_env, is_grok_key_name, rotate_grok_key
from tinyagentos.grok_build_agent.provision import FRAMEWORK_ID, select_grok_secret

logger = logging.getLogger(__name__)

_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = weakref.WeakKeyDictionary()


def _lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    return _LOCKS.setdefault(loop, asyncio.Lock())


def _field(agent, name: str):
    return agent.get(name) if isinstance(agent, dict) else getattr(agent, name, None)


async def rotate_for_secret_update(
    secret_name: str, new_value: str | None, holders: list[str], config_agents: list, store
) -> dict[str, str]:
    """Rewrite grok.env in each Grok Build agent holding the secret. Returns
    {agent: "rotated" | "failed: ..."}; one failure never stops the others.

    The key written is the one the deploy rule selects from what the agent
    holds *now* (read from the store under a lock), not the request's value:
    overlapping updates end with the stored key, and an update to a key the
    agent does not use changes nothing. An emptied key removes the file.
    ``new_value`` is only the trigger."""
    if not is_grok_key_name(secret_name):
        return {}
    grok_names = {_field(a, "name") for a in config_agents if _field(a, "framework") == FRAMEWORK_ID}
    results: dict[str, str] = {}
    async with _lock():
        for agent in holders:
            if agent not in grok_names:
                continue
            try:
                chosen = select_grok_secret(await store.get_agent_secrets(agent, source="secret-rotation"))
                if chosen is None or chosen["name"] != secret_name:
                    continue
                container = f"taos-agent-{agent}"
                if chosen["value"]:
                    await rotate_grok_key(container, chosen["value"],
                                          push=push_file, run=exec_in_container)
                else:
                    await clear_grok_env(container, run=exec_in_container)
                results[agent] = "rotated"
            except Exception as exc:  # message is key-free by construction
                logger.warning("xAI key rotation failed for %s: %s", agent, exc)
                results[agent] = f"failed: {exc}"
    return results

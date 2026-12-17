"""Rotate an XAI_API_KEY secret into the Grok Build agents that hold it."""
from __future__ import annotations

import logging

from tinyagentos.containers import exec_in_container, push_file
from tinyagentos.grok_build_agent.credentials import is_grok_key_name, rotate_grok_key
from tinyagentos.grok_build_agent.provision import FRAMEWORK_ID

logger = logging.getLogger(__name__)


def _field(agent, name: str):
    return agent.get(name) if isinstance(agent, dict) else getattr(agent, name, None)


async def rotate_for_secret_update(
    secret_name: str, new_value: str | None, holders: list[str], config_agents: list
) -> dict[str, str]:
    """Rewrite grok.env in each Grok Build agent holding the secret. Returns
    {agent: "rotated" | "failed: ..."}; one failure never stops the others."""
    if not is_grok_key_name(secret_name) or not new_value:
        return {}
    grok_names = {_field(a, "name") for a in config_agents if _field(a, "framework") == FRAMEWORK_ID}
    results: dict[str, str] = {}
    for agent in holders:
        if agent not in grok_names:
            continue
        try:
            await rotate_grok_key(f"taos-agent-{agent}", new_value,
                                  push=push_file, run=exec_in_container)
            results[agent] = "rotated"
        except Exception as exc:  # message is key-free by construction
            logger.warning("xAI key rotation failed for %s: %s", agent, exc)
            results[agent] = f"failed: {exc}"
    return results

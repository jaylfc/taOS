"""Rotate the KILO_API_KEY secret into the Kilo agents that hold it."""
from __future__ import annotations

import logging

from tinyagentos.containers import exec_in_container, push_file
from tinyagentos.kilo_agent.bridge_env import is_kilo_key_name
from tinyagentos.kilo_agent.rotation import rotate_kilo_key

logger = logging.getLogger(__name__)


def _is_kilo_agent(agent) -> bool:
    fw = agent.get("framework") if isinstance(agent, dict) else getattr(agent, "framework", None)
    return fw == "kilo"


def _name(agent) -> str:
    return agent.get("name") if isinstance(agent, dict) else getattr(agent, "name", "")


async def rotate_for_secret_update(
    secret_name: str, new_value: str | None, holders: list[str], config_agents: list
) -> dict[str, str]:
    """After a secret update: rewrite kilo.env and restart kilo-serve in each
    Kilo agent that holds KILO_API_KEY. Returns {agent: "rotated" | error text}.

    A failure for one agent is reported, not raised, so the secret update that
    already succeeded is not rolled back and the other agents still rotate.
    """
    if not is_kilo_key_name(secret_name) or not new_value:
        return {}
    kilo_names = {_name(a) for a in config_agents if _is_kilo_agent(a)}
    results: dict[str, str] = {}
    for agent in holders:
        if agent not in kilo_names:
            continue
        try:
            await rotate_kilo_key(
                f"taos-agent-{agent}", new_value, push=push_file, run=exec_in_container
            )
            results[agent] = "rotated"
        except Exception as exc:  # message is key-free by construction
            logger.warning("kilo key rotation failed for %s: %s", agent, exc)
            results[agent] = f"failed: {exc}"
    return results

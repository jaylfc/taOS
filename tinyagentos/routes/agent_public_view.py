"""An agent as a read of ``/api/agents`` returns it."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def _public_agent(agent: dict) -> dict:
    """An agent dict as a read returns it: without ``llm_key``.

    ``llm_key`` is the agent's bearer credential (``_resolve_agent_by_bearer``),
    so a response carrying it lets the reader act as the agent. No UI reads it
    and an import re-mints it, so no caller loses anything.
    """
    return {k: v for k, v in agent.items() if k != "llm_key"}


async def with_formerly(state, agents: list[dict]) -> list[dict]:
    """Add ``formerly`` (old handles) to agents linked to a registry identity."""
    registry = getattr(state, "agent_registry", None)
    if registry is None or getattr(registry, "_db", None) is None:
        return agents
    try:
        former = await registry.former_handles_by_agent()
    except Exception:  # noqa: BLE001 - decoration must not break the agent list
        logger.warning("former handle lookup failed", exc_info=True)
        return agents
    out = []
    for agent in agents:
        cid = agent.get("registry_canonical_id") or agent.get("canonical_id")
        names = [f["handle"] for f in former.get(cid, [])]
        out.append({**agent, "formerly": names} if names else agent)
    return out

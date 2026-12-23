"""The verified local listener ports a deploy may wire a container to."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tinyagentos.deployer import DeployRequest


def _gateway_port_for(req: DeployRequest) -> int:
    """The verified LLM gateway agent-listener port for a LOCAL deploy, or 0.

    Non-zero only when the caller passed the port of a listener this start
    verified (``extra_config["llm_gateway_port"]``, set from ``app.state``).
    Remote workers have no proxy device, so always 0.
    """
    if req.remote:
        return 0
    try:
        return int((req.extra_config or {}).get("llm_gateway_port") or 0)
    except (TypeError, ValueError):
        return 0


def _agent_controller_port_for(req: DeployRequest) -> int:
    """The verified agent controller listener port for a LOCAL deploy, or 0.

    Non-zero only when the caller passed the port of a listener this start
    verified (``extra_config["agent_controller_port"]``, set from ``app.state``).
    """
    try:
        return int((req.extra_config or {}).get("agent_controller_port") or 0)
    except (TypeError, ValueError):
        return 0

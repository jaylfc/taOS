"""Environment configuration for the taOS-Kilo bridge.

Read once at startup. The token is never logged or printed by any module in
this package.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

#: Default kilo serve address (loopback only, see install_kilo.sh).
DEFAULT_KILO_URL = "http://127.0.0.1:5899"

#: A single kilo turn may not run longer than this (seconds).
DEFAULT_TURN_TIMEOUT = 1800.0


@dataclass(frozen=True)
class BridgeConfig:
    """Everything the bridge needs from the environment."""

    bridge_url: str
    """taOS controller base URL, e.g. http://10.0.0.1:6969."""

    agent_name: str
    """This agent's slug; used for bootstrap and reply posting."""

    local_token: str
    """Bearer token for the taOS bridge endpoints. Never log this."""

    kilo_url: str = DEFAULT_KILO_URL
    """kilo serve base URL (loopback)."""

    turn_timeout: float = DEFAULT_TURN_TIMEOUT
    """Per-turn budget in seconds; a stalled turn is cut off with an error."""

    reconnect_delay: float = 2.0
    """Base delay between taOS SSE reconnect attempts (grows exponentially)."""

    max_retries: int = 3
    """Retries for reply POSTs and bootstrap fetches."""

    @classmethod
    def from_env(cls) -> "BridgeConfig":
        """Build config from environment; raises KeyError when a required
        variable is missing (the systemd unit always provides them)."""
        return cls(
            bridge_url=os.environ["TAOS_BRIDGE_URL"].rstrip("/"),
            agent_name=os.environ["TAOS_AGENT_NAME"],
            local_token=os.environ["TAOS_LOCAL_TOKEN"],
            kilo_url=os.environ.get("KILO_SERVE_URL", DEFAULT_KILO_URL).rstrip("/"),
            turn_timeout=float(os.environ.get("KILO_TURN_TIMEOUT", DEFAULT_TURN_TIMEOUT)),
        )

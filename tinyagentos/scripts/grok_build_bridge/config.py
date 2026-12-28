"""Environment configuration for the taOS-Grok Build bridge.

Read once at startup. The local token is never logged or printed by any
module in this package. The xAI key is NOT part of the config: it is read
per turn from ``key_file`` and handed only to the grok child process.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_GROK_BINARY = "/usr/local/bin/grok"
DEFAULT_WORKSPACE = "/root/grok-work"
DEFAULT_KEY_FILE = "/root/.config/taos/grok.env"

#: A single grok turn may not run longer than this (seconds).
DEFAULT_TURN_TIMEOUT = 1800.0


@dataclass(frozen=True)
class BridgeConfig:
    """Everything the bridge needs from the environment."""

    bridge_url: str
    agent_name: str
    local_token: str
    grok_binary: str = DEFAULT_GROK_BINARY
    workspace: str = DEFAULT_WORKSPACE
    """grok's --cwd: a git repo, so grok's project discovery stops here."""
    home: str = "/root"
    """HOME for grok: where ``grok login`` keeps the person's session."""
    key_file: str = DEFAULT_KEY_FILE
    model: str = ""
    """Empty = the account's default model."""
    turn_timeout: float = DEFAULT_TURN_TIMEOUT
    reconnect_delay: float = 2.0
    max_retries: int = 3

    @classmethod
    def from_env(cls) -> "BridgeConfig":
        """Build config from environment; raises KeyError when a required
        variable is missing (the systemd unit always provides them)."""
        return cls(
            bridge_url=os.environ["TAOS_BRIDGE_URL"].rstrip("/"),
            agent_name=os.environ["TAOS_AGENT_NAME"],
            local_token=os.environ["TAOS_LOCAL_TOKEN"],
            grok_binary=os.environ.get("GROK_BINARY", DEFAULT_GROK_BINARY),
            workspace=os.environ.get("GROK_WORKSPACE", DEFAULT_WORKSPACE),
            model=os.environ.get("GROK_MODEL", ""),
            turn_timeout=float(os.environ.get("GROK_TURN_TIMEOUT", DEFAULT_TURN_TIMEOUT)),
        )

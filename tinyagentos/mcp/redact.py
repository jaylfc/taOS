"""Keep the values of an MCP server's environment out of what is read back.

``config["env"]`` is merged into the server's environment at launch and may
carry a live credential.
"""
from __future__ import annotations

REDACTED_ENV_VALUE = "[redacted]"


def redact_config_env(config: dict | None) -> dict:
    """A copy of a server config with ``env`` values replaced; names are kept."""
    if not isinstance(config, dict):
        return {}
    redacted = dict(config)
    env = redacted.get("env")
    if isinstance(env, dict):
        redacted["env"] = {key: REDACTED_ENV_VALUE for key in env}
    return redacted

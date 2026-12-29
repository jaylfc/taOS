"""Credential rules on the tied sockets, on top of the address check.

The address has already named the agent. A credential that names somebody
else is refused. The route behind still does its own checks.
"""
from __future__ import annotations

from pathlib import Path


def _authorization(headers) -> list[str]:
    return [v.decode("latin-1") for k, v in headers if k.lower() == b"authorization"]


def _bearer(value: str) -> str | None:
    # The same reading as the auth middleware, so nothing slips between them.
    if not value.lower().startswith("bearer "):
        return None
    return value[7:].strip() or None


def llm_refusal(headers, agent: str, *, data_dir: Path) -> str | None:
    """The model port: a key that is presented must be this agent's own.

    The machine's own local token is nobody's agent key, so it is refused too.
    No credential at all is left to the gateway to reject.
    """
    from tinyagentos.llm_gateway.auth import agent_of_key

    values = _authorization(headers)
    if not values:
        return None
    if len(values) > 1:
        return "more than one Authorization header"
    token = _bearer(values[0])
    if token is None:
        return None
    if agent_of_key(token, data_dir) != agent:
        return "this key does not belong to the agent at this address"
    return None


def controller_refusal(headers, agent: str, *, auth, data_dir: Path) -> str | None:
    """The controller port: a per-agent token or agent key must be this
    agent's own. The machine's own local token is refused: the deployer never
    gives it to an agent."""
    from tinyagentos.llm_gateway.auth import agent_of_key, is_host_token

    for value in _authorization(headers):
        token = _bearer(value)
        if token is None:
            continue
        if is_host_token(token, data_dir):
            return "the machine's own token is not an agent's"
        for owner in (auth.get_local_token_agent(token), agent_of_key(token, data_dir)):
            if owner is not None and owner != agent:
                return "this credential belongs to another agent"
    return None

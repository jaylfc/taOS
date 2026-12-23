# tinyagentos/agent_permissions.py
"""Per-agent permissions schema: recorded, explicitly NOT enforced.

jaylfc/taOS#133 (the slice Jay decided 2026-12-09: "per-agent permissions
schema (recorded, enforcement later)"). Every agent currently runs with its
container's full capabilities; the adjacent app-permission / scope-grant
models (``routes/app_permissions.py``, the registry grants) are a different
concern. This module lays the schema and records the grants an agent (or its
manifest) declares, so enforcement can be layered on later without a
migration.

RECORDING ONLY. Nothing here decides "may this agent do X". There is
deliberately no enforcement function, and the test suite pins that absence
(``test_permissions_recorded_only_never_enforced``). Enforcement is a later
card with its own lead decision.

The schema mirrors the manifest permissions section described in the card:
filesystem read|write|none, network allow|deny|allowlist (with an optional
allowlist), clipboard yes|no, camera yes|no, audio yes|no.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

# The declared permission kinds. ``yes``/``no`` are the card's wording for the
# boolean grants; ``allow``/``deny``/``allowlist`` for network.
FilesystemMode = Literal["read", "write", "none"]
NetworkMode = Literal["allow", "deny", "allowlist"]
YesNo = Literal["yes", "no"]


class AgentPermissions(BaseModel):
    """The permissions an agent declares. Recorded, not enforced.

    Every field defaults to None and only the fields actually sent are kept
    (`exclude_unset`): an undeclared field stays undeclared instead of being
    stored as a grant. The record is what the OWNER grants, so a partial
    declaration must not invent the missing ones.
    """

    model_config = ConfigDict(extra="forbid")

    filesystem: FilesystemMode | None = None
    network: NetworkMode | None = None
    # Only meaningful when network == "allowlist"; recorded when sent.
    network_allowlist: list[str] | None = None
    clipboard: YesNo | None = None
    camera: YesNo | None = None
    audio: YesNo | None = None

    def to_dict(self) -> dict[str, Any]:
        """The declared grants as a plain dict, for recording on the agent.

        Only the fields that were actually sent; undeclared fields are absent.
        """
        return self.model_dump(exclude_unset=True)


def validate_permissions(raw: Any) -> AgentPermissions:
    """Validate a raw permissions mapping against the schema.

    Raises ``pydantic.ValidationError`` on an unknown key or an out-of-enum
    value, so a bad declaration is rejected at the boundary instead of being
    recorded and silently trusted later.
    """
    return AgentPermissions.model_validate(raw)


def record_agent_permissions(config: Any, agent_name: str, raw: Any) -> dict | None:
    """Validate *raw* and record the grants on the named agent in *config*.

    Returns the recorded agent dict, or None when the agent is not in
    *config*. The grants are written to ``agent["permissions"]`` as a plain
    dict; the caller persists *config* through its own channel. Nothing here
    gates any agent action.
    """
    perms = validate_permissions(raw)
    agent = next((a for a in config.agents if a.get("name") == agent_name), None)
    if agent is None:
        return None
    agent["permissions"] = perms.to_dict()
    return agent


def permissions_for_agent(config: Any, agent_name: str) -> dict | None:
    """The recorded grants for *agent_name*, or None when undeclared."""
    agent = next((a for a in config.agents if a.get("name") == agent_name), None)
    if agent is None:
        return None
    perms = agent.get("permissions")
    return perms if isinstance(perms, dict) else None
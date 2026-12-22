"""Shared naming for an agent's Incus container.

Every route that acts on an agent container builds its target from the agent
record through :func:`agent_container_target`, so a name that exists on two
machines acts only on the machine in the record.

The qualified form is ``<remote>:taos-agent-<name>`` and is what ``incus``
accepts for a container in a nested incus (``incus remote list``). Unqualified
``taos-agent-<name>`` means the controller's own incus. That is exactly the
form :func:`tinyagentos.routes.agent_versions._container_name` built by hand,
now in one place.

A record's machine is decided by its ``remote`` field. A record with none is
local: the controller's own incus.
"""
from __future__ import annotations

import re

# Both halves of a container target -- the remote and the agent name -- are
# plain tokens: "remote:container" is the qualified form, so a name that
# smuggles a colon would silently parse as a different remote.
_CONTAINER_TOKEN_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class InvalidContainerTargetError(Exception):
    """The agent's container target is not a valid incus target."""


def agent_container_target(agent: dict) -> str:
    """Return the incus target for *agent*'s container.

    Local agents get ``taos-agent-<name>``; agents deployed to an enrolled
    worker get ``<remote>:taos-agent-<name>``. Raises
    :class:`InvalidContainerTargetError` for an unparseable name or remote.
    """
    name = agent.get("name")
    remote = agent.get("remote")
    if not isinstance(name, str) or not _CONTAINER_TOKEN_RE.match(name):
        raise InvalidContainerTargetError(f"invalid agent name {name!r}")
    container = f"taos-agent-{name}"
    if not remote:
        return container
    if not isinstance(remote, str) or not _CONTAINER_TOKEN_RE.match(remote):
        raise InvalidContainerTargetError(f"invalid remote {remote!r} in agent {name}")
    return f"{remote}:{container}"


def agent_container_name(agent: dict) -> str:
    """The container name *part* of :func:`agent_container_target`, un-qualified.

    Used by code that reports the container to a person rather than driving
    incus with it.
    """
    name = agent.get("name")
    if not isinstance(name, str) or not _CONTAINER_TOKEN_RE.match(name):
        raise InvalidContainerTargetError(f"invalid agent name {name!r}")
    return f"taos-agent-{name}"

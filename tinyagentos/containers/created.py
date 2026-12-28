"""Every container taOS creates goes into the controller's record."""
from __future__ import annotations

import json
import logging

from tinyagentos import containers

logger = logging.getLogger(__name__)

_on_created = None


def set_creation_recorder(hook) -> None:
    """``await hook(name, remote, project, uuid)`` after every LXC creation."""
    global _on_created
    _on_created = hook


async def _remote_project(remote: str, name: str) -> str:
    code, output = await containers._run(["incus", "list", f"{remote}:", "--all-projects", "-f", "json"])
    try:
        return next(i["project"] for i in json.loads(output) if i["name"] == name)
    except (ValueError, TypeError, KeyError, StopIteration):
        return "default"


async def record_created(name: str, remote: str | None = None) -> None:
    """Never fails the creation: the container is there either way."""
    if _on_created is None:
        return
    try:
        target = f"{remote}:{name}" if remote else name
        code, output = await containers._run(["incus", "config", "get", target, "volatile.uuid"])
        if remote:
            project = await _remote_project(remote, name)
        else:
            project = await containers._resolve_container_project(name) or "default"
        await _on_created(name, remote, project, output.strip() if code == 0 else "")
    except Exception:
        logger.warning("could not record the new container %s", name, exc_info=True)

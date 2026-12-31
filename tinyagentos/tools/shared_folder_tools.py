"""Agent-side tools for the shared folders inside containers (Virtual NAS N2).

The MCP and skill-exec surface of "a shared folder appears inside a container
taOS made". Both call the SAME engine the HTTP routes call
(``app.state.share_containers``), so an agent's tool call and the owner's API
call take one path and one set of rules: the container is found by the taOS
record, the rights come only from ``SharedFolderManager.allows``, and a
one-folder changer is read only inside and writes through the API. Only the
owner of the share or an admin may attach or detach (card 6); the engine
enforces that through ``allows(..., "manage")``.
"""

from __future__ import annotations

import logging

from fastapi import Request

logger = logging.getLogger(__name__)


async def _folder_id(args: dict):
    """The folder id from the call arguments, or an error dict."""
    raw = (args or {}).get("folder_id")
    if raw is None or not isinstance(raw, (int, str)):
        return None, {"error": "folder_id is required"}
    try:
        return int(raw), None
    except (TypeError, ValueError):
        return None, {"error": "folder_id must be a number"}


async def execute_shared_folder_attach(args: dict, request: Request) -> dict:
    """Show a shared folder inside the calling agent's container.

    The same logic as POST /api/shared-folders/{id}/containers: the engine
    finds the container by the taOS record, asks allows() for every right, and
    refuses when the container does not map its root to the taOS user.
    """
    from tinyagentos.routes.shared_folder_containers import _member_for
    from tinyagentos.shared_folder_containers import ShareContainerError

    folder_id, error = await _folder_id(args)
    if error:
        return error
    agent = (args or {}).get("agent") or (args or {}).get("agent_name")
    if not agent or not isinstance(agent, str):
        return {"error": "agent is required"}
    member = await _member_for(request)
    if member is None:
        return {"error": "no authenticated caller"}
    try:
        return await request.app.state.share_containers.attach(
            member, folder_id, agent)
    except ShareContainerError as exc:
        return {"error": exc.message}


async def execute_shared_folder_detach(args: dict, request: Request) -> dict:
    """Take a shared folder out of the calling agent's container.

    The same logic as DELETE /api/shared-folders/{id}/containers/{agent}.
    """
    from tinyagentos.routes.shared_folder_containers import _member_for
    from tinyagentos.shared_folder_containers import ShareContainerError

    folder_id, error = await _folder_id(args)
    if error:
        return error
    agent = (args or {}).get("agent") or (args or {}).get("agent_name")
    if not agent or not isinstance(agent, str):
        return {"error": "agent is required"}
    member = await _member_for(request)
    if member is None:
        return {"error": "no authenticated caller"}
    try:
        return await request.app.state.share_containers.detach(
            member, folder_id, agent)
    except ShareContainerError as exc:
        return {"error": exc.message}

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import (
    CurrentUser,
    current_user,
    require_agent_owner_or_admin,
)
from tinyagentos.agent_messages_access import require_agent_messages_read

logger = logging.getLogger(__name__)

router = APIRouter()


async def _require_agent_access(
    request: Request, name: str, user: CurrentUser = Depends(current_user)
) -> None:
    """Only the agent's owner, an admin, or the agent itself may read its data.

    A per-agent local token maps to the admin user, so the owner check alone
    would let agent A read agent B's messages; a bound token is fenced to its
    own agent first. Runs before any lookup, so an unknown agent and someone
    else's agent both answer 403.
    """
    bound = getattr(request.state, "agent_name", None)
    if bound and bound != name:
        raise HTTPException(status_code=403, detail="forbidden")
    await require_agent_owner_or_admin(request, user, name)


class SendMessageRequest(BaseModel):
    from_agent: str
    message: str
    tool_calls: list | None = None
    tool_results: list | None = None
    reasoning: str = ""
    depth: int = 2
    metadata: dict | None = None


# ---------------------------------------------------------------------------
# Messages view
# ---------------------------------------------------------------------------


@router.get("/api/agents/{name}/workspace/messages/contacts", dependencies=[Depends(_require_agent_access)])
async def api_agent_contacts(request: Request, name: str):
    """List agents this agent has communicated with + unread counts."""
    msg_store = request.app.state.agent_messages
    contacts = await msg_store.get_contacts(name)
    return contacts


@router.get("/api/agents/{name}/messages", dependencies=[Depends(require_agent_messages_read)])
async def api_agent_messages(request: Request, name: str, limit: int = 50, depth: int = 2):
    msg_store = request.app.state.agent_messages
    messages = await msg_store.get_messages(name, limit=limit, depth=depth)
    return messages


@router.post("/api/agents/{name}/messages")
async def api_send_message(
    request: Request,
    name: str,
    body: SendMessageRequest,
    user: CurrentUser = Depends(current_user),
):
    # An agent may message any agent, but only under its own name; a person
    # may message only an agent they own (or any agent, as an admin).
    bound = getattr(request.state, "agent_name", None)
    if bound:
        if body.from_agent != bound:
            raise HTTPException(status_code=403, detail="forbidden")
    else:
        await require_agent_owner_or_admin(request, user, name)
    msg_store = request.app.state.agent_messages
    msg_id = await msg_store.send(
        from_agent=body.from_agent,
        to_agent=name,
        message=body.message,
        tool_calls=body.tool_calls,
        tool_results=body.tool_results,
        reasoning=body.reasoning,
        depth=body.depth,
        metadata=body.metadata,
    )
    return {"id": msg_id, "status": "sent"}


# ---------------------------------------------------------------------------
# Files view — routes live in tinyagentos/routes/agent_workspace.py.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# LLM Usage
# ---------------------------------------------------------------------------


@router.get("/api/agents/{name}/workspace/usage", dependencies=[Depends(_require_agent_access)])
async def api_agent_usage(request: Request, name: str):
    """Get LLM usage stats for an agent's virtual key."""
    # Read from taOS's own key + budget stores: works with LiteLLM stopped.
    proxy = getattr(request.app.state, "llm_proxy", None)
    if not proxy:
        return {"available": False, "message": "LLM proxy not configured"}
    # Look up the agent's key alias
    config = request.app.state.config
    agent = None
    for a in config.agents:
        if a.get("name") == name:
            agent = a
            break
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    llm_key = agent.get("llm_key")
    if not llm_key:
        return {"available": False, "message": "No LLM key assigned to this agent"}
    usage = await proxy.get_key_usage(llm_key)
    if usage is None:
        return {"available": False, "message": "Could not fetch usage data"}
    return {"available": True, "usage": usage}


# Keep legacy files endpoint for backward compatibility
@router.get("/api/agents/{name}/files", dependencies=[Depends(_require_agent_access)])
async def api_agent_files(request: Request, name: str):
    """List files in agent's workspace directory (legacy endpoint)."""
    data_dir = request.app.state.config_path.parent
    base = (data_dir / "workspaces").resolve()
    workspace_dir = (base / name).resolve()
    # ``name`` comes from the URL: "..", or an encoded slash, must not turn the
    # listing into one of the data dir or anything above it.
    if workspace_dir == base or not workspace_dir.is_relative_to(base):
        return JSONResponse({"error": "invalid agent name"}, status_code=400)
    if not workspace_dir.exists():
        return []
    files = []
    for f in sorted(workspace_dir.iterdir()):
        if f.is_file():
            files.append({
                "name": f.name,
                "size": f.stat().st_size,
                "modified": f.stat().st_mtime,
            })
    return files

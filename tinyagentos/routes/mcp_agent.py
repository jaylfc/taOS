"""POST /mcp/agent: the taOS MCP server (streamable HTTP) for deployed agents.

The credential is the agent's own gateway key, presented as a Bearer. The
middleware exempts exactly this path; this route owns the check, like the LLM
gateway routes. Only a key of kind "agent" is accepted, and the agent it is
bound to is the only identity used: it decides the tool list and every call.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from tinyagentos.llm_gateway.auth import gateway_caller
from tinyagentos.llm_gateway.errors import GatewayError
from tinyagentos.mcp.agent_server import E_INVALID, E_PARSE, TaosMcpServer, jsonrpc_error
from tinyagentos.routes.skill_exec import SKILL_IMPLEMENTATIONS, run_skill
from tinyagentos.skill_tools import build_tool_defs

router = APIRouter()

MCP_PATH = "/mcp/agent"


def _unauthorized() -> JSONResponse:
    return JSONResponse(jsonrpc_error(None, -32001, "missing or invalid credentials"), status_code=401,
                        headers={"WWW-Authenticate": "Bearer"})


def _agent_of(request: Request):
    """The agent a valid agent key is bound to, or a ready 401/other response."""
    try:
        caller = gateway_caller(request)
    except GatewayError as exc:
        return _unauthorized() if exc.status == 401 else exc.response()
    if caller.kind != "agent":
        return _unauthorized()
    return caller.caller_id


@router.post(MCP_PATH)
async def mcp_agent(request: Request):
    agent = _agent_of(request)
    if not isinstance(agent, str):
        return agent
    try:
        payload = json.loads(await request.body())
    except ValueError:
        return JSONResponse(jsonrpc_error(None, E_PARSE, "parse error"), status_code=400)

    # The caller is this agent and nothing else: skill-exec's own fence
    # (assignment check, governance gate, receipts) keys off these.
    request.state.via = "agent_token"
    request.state.agent_name = agent
    request.state.is_admin = False
    skills = request.app.state.skills

    async def tool_defs(name: str) -> list[dict]:
        return await build_tool_defs(skills, name, SKILL_IMPLEMENTATIONS)

    server = TaosMcpServer(request, agent, tool_defs, run_skill)
    if isinstance(payload, list):
        if not payload:
            return JSONResponse(jsonrpc_error(None, E_INVALID, "empty batch"), status_code=400)
        replies = [r for r in [await server.handle(m) for m in payload] if r is not None]
        return JSONResponse(replies) if replies else Response(status_code=202)
    reply = await server.handle(payload)
    return JSONResponse(reply) if reply is not None else Response(status_code=202)


@router.get(MCP_PATH)
@router.delete(MCP_PATH)
async def mcp_agent_no_stream(request: Request):
    """No server-initiated stream and no session to end: say so after the key check."""
    agent = _agent_of(request)
    if not isinstance(agent, str):
        return agent
    return Response(status_code=405, headers={"Allow": "POST"})

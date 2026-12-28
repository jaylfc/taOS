"""taOS as an MCP server for its own agents (streamable HTTP, JSON replies).

Implements the small JSON-RPC subset an MCP client needs to use tools:
``initialize``, ``ping``, ``tools/list``, ``tools/call`` and the
``notifications/*`` it sends back. An agent sees exactly the skills assigned
to it (the same list as ``GET /api/skill-exec/tools``) and a call runs through
``routes.skill_exec.run_skill``, the code behind
``POST /api/skill-exec/{skill}/call``. Nothing about skills is decided here.

``chat_ref`` is never the model's job: for tools that post into a chat the
controller fills it from the conversation the agent is answering right now
(``AgentTurnTracker``). A model-supplied one is honoured only for a channel the
agent is a member of.
"""
from __future__ import annotations

import json
from typing import Any

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "taos-skills", "version": "1"}

# skills whose result is posted into a chat (the tool arg is chat_ref)
CHAT_REF_SKILLS = frozenset({"image_generation"})

# What the model is told, replacing the HTTP-flavoured text in the skill row
# (which asks for a chat_ref). Only skills listed here are rewritten.
DESCRIPTION_OVERRIDES = {
    "image_generation": (
        "Generate an image from a text prompt. Returns at once with a job id; the image is "
        "posted into this conversation when it is ready, so tell the person you will post it "
        "and finish your reply. Do not wait, poll or draw the image yourself."
    ),
}

E_PARSE, E_INVALID, E_METHOD, E_PARAMS = -32700, -32600, -32601, -32602


def jsonrpc_error(rid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _ok(rid: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _mcp_tool(defn: dict) -> dict:
    fn = defn["function"]
    params = json.loads(json.dumps(fn.get("parameters") or {"type": "object", "properties": {}}))
    if defn["skill_id"] in CHAT_REF_SKILLS:
        (params.get("properties") or {}).pop("chat_ref", None)
        if isinstance(params.get("required"), list):
            params["required"] = [k for k in params["required"] if k != "chat_ref"]
    return {
        "name": fn["name"],
        "description": DESCRIPTION_OVERRIDES.get(defn["skill_id"], fn.get("description", "")),
        "inputSchema": params,
    }


def _text_result(payload: Any, is_error: bool) -> dict:
    text = payload if isinstance(payload, str) else json.dumps(payload, default=str)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


class TaosMcpServer:
    """One agent's view: every method acts for ``agent`` and nobody else."""

    def __init__(self, request, agent: str, tool_defs_fn, run_skill_fn):
        self._request = request
        self._agent = agent
        self._tool_defs = tool_defs_fn
        self._run_skill = run_skill_fn

    async def handle(self, msg: Any) -> dict | None:
        """One JSON-RPC message in, the reply out (None for a notification)."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return jsonrpc_error(msg.get("id") if isinstance(msg, dict) else None, E_INVALID, "invalid request")
        rid, method = msg.get("id"), msg["method"]
        if "id" not in msg:
            return None  # notification (initialized, cancelled, ...): no reply
        params = msg.get("params") or {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            return _ok(rid, {"protocolVersion": version, "serverInfo": SERVER_INFO,
                             "capabilities": {"tools": {"listChanged": False}}})
        if method == "ping":
            return _ok(rid, {})
        if method == "tools/list":
            defs = await self._tool_defs(self._agent)
            return _ok(rid, {"tools": [_mcp_tool(d) for d in defs]})
        if method == "tools/call":
            return await self._call(rid, params)
        return jsonrpc_error(rid, E_METHOD, f"method not found: {method}")

    async def _call(self, rid: Any, params: dict) -> dict:
        name, args = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            return jsonrpc_error(rid, E_PARAMS, "tools/call needs a name and an arguments object")
        defn = next((d for d in await self._tool_defs(self._agent) if d["function"]["name"] == name), None)
        if defn is None:
            return jsonrpc_error(rid, E_PARAMS, f"unknown tool: {name}")
        skill_id = defn["skill_id"]
        args = {k: v for k, v in args.items() if k != "agent_name"}
        args["agent_name"] = self._agent
        if skill_id in CHAT_REF_SKILLS:
            problem = await self._fill_chat_ref(args)
            if problem:
                return _ok(rid, _text_result({"error": problem}, True))
        response = await self._run_skill(skill_id, args, self._request)
        try:
            body = json.loads(response.body)
        except (ValueError, AttributeError):
            body = {"error": "tool returned an unreadable result"}
        failed = response.status_code >= 400 or (isinstance(body, dict) and "error" in body and not body.get("success"))
        return _ok(rid, _text_result(body, failed))

    async def _fill_chat_ref(self, args: dict) -> str | None:
        """Set args["chat_ref"]; return a refusal message, or None when fine."""
        state = self._request.app.state
        explicit = args.pop("chat_ref", None)
        if explicit:
            channel = await state.chat_channels.get_channel(str(explicit))
            if channel is None or self._agent not in (channel.get("members") or []):
                return "chat_ref refused: that channel does not exist or this agent is not a member"
            args["chat_ref"] = channel["id"]
            return None
        turns = getattr(getattr(state, "bridge_sessions", None), "turns", None)
        turn = turns.current(self._agent) if turns is not None else None
        if turn is not None:
            args["chat_ref"] = turn["channel_id"]
        return None

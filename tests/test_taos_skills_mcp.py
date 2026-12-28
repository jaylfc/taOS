"""taOS as an MCP server for its own agents: POST /mcp/agent.

Everything goes through the real app and the real middleware: a real gateway
key for an agent, the real skill store, the real bridge registry for the
"which chat is the agent answering" record. Only the GPU broker is a fake (it
records what was submitted).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

AGENT = "test-agent"
MCP = "/mcp/agent"
HERMES_SH = Path(__file__).resolve().parent.parent / "tinyagentos" / "scripts" / "install_hermes.sh"


class FakeBroker:
    def __init__(self):
        self.submitted: list[dict] = []

    async def submit(self, **kw):
        self.submitted.append(kw)
        return f"job-{len(self.submitted)}"


def _rpc(method, params=None, rid=1):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}


def _mint(app, agent=AGENT):
    from tinyagentos.llm_gateway.auth import mint_gateway_key
    return mint_gateway_key(bound_to=agent, kind="agent", allowed_models=["m"], data_dir=app.state.data_dir)


@pytest_asyncio.fixture
async def mcp(app, client, monkeypatch):
    """(bearer client, key, broker, app) with image_generation + file_read assigned to the agent."""
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    skills = app.state.skills
    if skills._db is None:
        await skills.init()
    await skills.assign_skill(AGENT, "image_generation")
    await skills.assign_skill(AGENT, "file_read")
    broker = FakeBroker()
    app.state.gpu_broker = broker
    if getattr(app.state, "bridge_sessions", None) is None:  # built at app start-up, not by create_app
        from tinyagentos.bridge_session import BridgeSessionRegistry
        app.state.bridge_sessions = BridgeSessionRegistry(
            chat_messages=app.state.chat_messages, chat_channels=app.state.chat_channels,
            chat_hub=app.state.chat_hub)
    key = _mint(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        yield bare, key, broker, app


def _auth(key):
    return {"Authorization": f"Bearer {key}"}


async def _call(bare, key, name, arguments, rid=2):
    r = await bare.post(MCP, json=_rpc("tools/call", {"name": name, "arguments": arguments}, rid), headers=_auth(key))
    assert r.status_code == 200, r.text
    return r.json()["result"]


async def _answering(app, channel_id, message_id="m1", agent=AGENT):
    """The controller dispatches a chat message to the agent (real registry)."""
    await app.state.bridge_sessions.enqueue_user_message(
        agent, {"id": message_id, "trace_id": message_id, "channel_id": channel_id, "from": "user", "text": "draw a cat"})


async def _channel(app, members, name="c"):
    return await app.state.chat_channels.create_channel(name, "dm", "user", members=members)


@pytest.mark.asyncio
async def test_tools_list_is_exactly_the_agents_assigned_skills(mcp):
    bare, key, _, app = mcp
    init = await bare.post(MCP, json=_rpc("initialize", {"protocolVersion": "2025-06-18"}), headers=_auth(key))
    assert init.status_code == 200 and init.json()["result"]["capabilities"] == {"tools": {"listChanged": False}}
    r = await bare.post(MCP, json=_rpc("tools/list"), headers=_auth(key))
    tools = r.json()["result"]["tools"]
    assert sorted(t["name"] for t in tools) == ["file_read", "generate_image"]
    gen = next(t for t in tools if t["name"] == "generate_image")
    assert "chat_ref" not in gen["inputSchema"]["properties"]
    assert "prompt" in gen["inputSchema"]["properties"]
    # another agent with one skill sees only its own
    await app.state.skills.assign_skill("other-agent", "file_read")
    other = _mint(app, "other-agent")
    r2 = await bare.post(MCP, json=_rpc("tools/list"), headers=_auth(other))
    assert [t["name"] for t in r2.json()["result"]["tools"]] == ["file_read"]


@pytest.mark.asyncio
async def test_generate_image_enqueues_with_the_channel_the_agent_is_answering(mcp):
    bare, key, broker, app = mcp
    ch = await _channel(app, [AGENT, "user"])
    await _answering(app, ch["id"])
    res = await _call(bare, key, "generate_image", {"prompt": "a cat"})
    assert res["isError"] is False
    body = json.loads(res["content"][0]["text"])
    assert body["job_id"] == "job-1" and "post it here" in body["message"]
    assert len(broker.submitted) == 1
    assert broker.submitted[0]["chat_ref"] == ch["id"]
    assert broker.submitted[0]["agent"] == AGENT


@pytest.mark.asyncio
async def test_turn_ends_with_the_final_reply(mcp):
    bare, key, broker, app = mcp
    ch = await _channel(app, [AGENT, "user"])
    await _answering(app, ch["id"])
    await app.state.bridge_sessions.record_reply(
        AGENT, {"kind": "final", "trace_id": "m1", "id": "r1", "content": "on it", "channel_id": ch["id"]})
    await _call(bare, key, "generate_image", {"prompt": "a cat"})
    assert broker.submitted[0]["chat_ref"] is None


@pytest.mark.asyncio
async def test_foreign_chat_ref_is_refused(mcp):
    bare, key, broker, app = mcp
    mine = await _channel(app, [AGENT, "user"], "mine")
    foreign = await _channel(app, ["someone-else", "user"], "foreign")
    await _answering(app, mine["id"])
    res = await _call(bare, key, "generate_image", {"prompt": "a cat", "chat_ref": foreign["id"]})
    assert res["isError"] is True and "refused" in res["content"][0]["text"]
    assert broker.submitted == []
    ok = await _call(bare, key, "generate_image", {"prompt": "a cat", "chat_ref": mine["id"]}, rid=3)
    assert ok["isError"] is False and broker.submitted[0]["chat_ref"] == mine["id"]


@pytest.mark.asyncio
async def test_unassigned_tool_is_unknown(mcp):
    bare, key, _, _ = mcp
    r = await bare.post(MCP, json=_rpc("tools/call", {"name": "code_exec", "arguments": {"code": "1"}}), headers=_auth(key))
    assert r.json()["error"]["code"] == -32602


@pytest.mark.asyncio
async def test_revoked_or_foreign_credentials_are_401(mcp, client):
    from tinyagentos.llm_gateway.auth import revoke_keys_for
    bare, key, _, app = mcp
    assert (await bare.post(MCP, json=_rpc("tools/list"), headers=_auth(key))).status_code == 200
    assert revoke_keys_for(AGENT, data_dir=app.state.data_dir) >= 1
    assert (await bare.post(MCP, json=_rpc("tools/list"), headers=_auth(key))).status_code == 401
    assert (await bare.post(MCP, json=_rpc("tools/list"))).status_code == 401
    assert (await bare.post(MCP, json=_rpc("tools/list"), headers=_auth("sk-nope"))).status_code == 401
    # a signed-in session is not an agent
    assert (await client.post(MCP, json=_rpc("tools/list"))).status_code == 401


def _hermes_config_block() -> str:
    text = HERMES_SH.read_text()
    m = re.search(r"python3 - <<'PYEOF'\n(.*?)\nPYEOF", text, re.S)
    assert m, "config patch block not found in install_hermes.sh"
    return m.group(1)


def _run_block(cfg: Path, env_extra: dict) -> dict:
    code = _hermes_config_block().replace("/root/.hermes/config.yaml", str(cfg))
    env = {**os.environ, "TAOS_MODEL_ENV": "m", "TAOS_LLM_KEY_ENV": "sk-agent-key", **env_extra}
    subprocess.run([sys.executable, "-c", code], check=True, env=env, capture_output=True)
    return yaml.safe_load(cfg.read_text())


def test_hermes_deploy_writes_the_taos_mcp_entry(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml.safe_dump({"mcp_servers": {"mine": {"url": "http://x/mcp"}}}))
    data = _run_block(cfg, {"TAOS_BRIDGE_URL_ENV": "http://127.0.0.1:6969"})
    assert data["mcp_servers"]["taos"] == {
        "url": "http://127.0.0.1:6969/mcp/agent",
        "headers": {"Authorization": "Bearer sk-agent-key"},
    }
    assert data["mcp_servers"]["mine"] == {"url": "http://x/mcp"}  # the owner's own entries survive
    again = _run_block(cfg, {"TAOS_BRIDGE_URL_ENV": "http://127.0.0.1:6969"})
    assert again == data  # idempotent


def test_mcp_tool_strips_chat_ref_from_required_list():
    from tinyagentos.mcp.agent_server import _mcp_tool

    tool = _mcp_tool({
        "skill_id": "image_generation",
        "function": {
            "name": "generate_image",
            "description": "old",
            "parameters": {
                "type": "object",
                "properties": {"prompt": {"type": "string"}, "chat_ref": {"type": "string"}},
                "required": ["prompt", "chat_ref"],
            },
        },
    })
    assert "chat_ref" not in tool["inputSchema"]["properties"]
    assert tool["inputSchema"]["required"] == ["prompt"]

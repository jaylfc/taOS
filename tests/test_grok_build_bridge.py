"""The taOS-Grok Build bridge: taOS SSE in, one ``grok`` run per turn out.

Mirrors the kilo bridge tests (client, turn loop, session reuse, dedup,
per-conversation serialisation, bus-approval gate, module size) for the
grok_build_bridge package, plus what is new for grok: the xAI key is read
per turn from the 0600 grok.env file into the child's environment only, and
the modules shared with kilo_bridge are vendored byte-identical (drift guard).
"""
from __future__ import annotations

import asyncio
import base64
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "tinyagentos" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from grok_build_bridge import main as bridge_main  # noqa: E402
from grok_build_bridge.config import BridgeConfig  # noqa: E402
from grok_build_bridge.main import GrokBridge  # noqa: E402
from grok_fake_cli import (  # noqa: E402
    ERROR_NOT_SIGNED_IN,
    dumped_argv,
    dumped_env,
    ok_json,
    write_stub,
)
from kilo_identity.bus_gate import GateStop  # noqa: E402

BRIDGE_DIR = SCRIPTS / "grok_build_bridge"
KILO_BRIDGE_DIR = SCRIPTS / "kilo_bridge"
CHANNEL = {"reply_url": "http://taos.test/reply", "events_url": "http://taos.test/events"}
KEY = "xai-BRIDGEKEY000111222333"


def _cfg(tmp_path, binary, **over) -> BridgeConfig:
    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    base = dict(bridge_url="http://taos.test", agent_name="grok-agent", local_token="***",
                grok_binary=binary, workspace=str(ws), home=str(tmp_path),
                key_file=str(tmp_path / "grok.env"), turn_timeout=10.0)
    base.update(over)
    return BridgeConfig(**base)


def _evt(msg_id, thread="th-1", text="hello"):
    return {"id": msg_id, "trace_id": msg_id, "text": text,
            "channel_id": "ch-1", "thread_id": thread}


def _bridge(cfg):
    bridge = GrokBridge(cfg)
    posted: list[dict] = []

    async def fake_post(channel, msg_id, trace_id, kind, **fields):
        posted.append({"kind": kind, "id": msg_id, **fields})
        return True

    bridge._taos.post_reply = fake_post
    bridge._taos.post_thinking = AsyncMock()
    return bridge, posted


# ---------------------------------------------------------------- one turn
@pytest.mark.asyncio
async def test_turn_posts_final_reply(tmp_path):
    bridge, posted = _bridge(_cfg(tmp_path, write_stub(tmp_path / "bin", ok_json("pong", "s1"))))
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1"))
    finally:
        await bridge.close()
    assert posted == [{"kind": "final", "id": "m1", "channel_id": "ch-1", "content": "pong"}]
    assert bridge._taos.post_thinking.await_count == 2  # start and end


@pytest.mark.asyncio
async def test_session_reused_per_conversation(tmp_path):
    d = tmp_path / "bin"
    bridge, _ = _bridge(_cfg(tmp_path, write_stub(d, ok_json("pong", "s-a"))))
    seen: list[list[str]] = []
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1", "th-1"))
        seen.append(dumped_argv(d))
        await bridge.handle_user_message(CHANNEL, _evt("m2", "th-1"))
        seen.append(dumped_argv(d))
        await bridge.handle_user_message(CHANNEL, _evt("m3", "th-2"))
        seen.append(dumped_argv(d))
    finally:
        await bridge.close()
    assert "--resume" not in seen[0]
    assert seen[1][seen[1].index("--resume") + 1] == "s-a"
    assert "--resume" not in seen[2], "a new conversation starts a new grok session"
    assert bridge._sessions == {"th-1": "s-a", "th-2": "s-a"}


@pytest.mark.asyncio
async def test_not_signed_in_gives_one_error_and_no_session(tmp_path):
    bridge, posted = _bridge(_cfg(tmp_path, write_stub(tmp_path / "bin", ERROR_NOT_SIGNED_IN, rc=1)))
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1"))
    finally:
        await bridge.close()
    assert [p["kind"] for p in posted] == ["error"]
    assert "grok login" in posted[0]["error"]
    assert bridge._sessions == {}


@pytest.mark.asyncio
async def test_failed_resume_drops_the_session(tmp_path):
    """A resume that fails would fail every later turn; the next message
    starts a fresh grok session."""
    d = tmp_path / "bin"
    bridge, posted = _bridge(_cfg(tmp_path, write_stub(d, ERROR_NOT_SIGNED_IN, rc=1)))
    bridge._sessions["th-1"] = "stale"
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1", "th-1"))
        argv = dumped_argv(d)
        assert argv[argv.index("--resume") + 1] == "stale"
        assert bridge._sessions == {}
        write_stub(d, ok_json("pong", "fresh"))
        await bridge.handle_user_message(CHANNEL, _evt("m2", "th-1"))
        assert "--resume" not in dumped_argv(d)
        assert bridge._sessions == {"th-1": "fresh"}
    finally:
        await bridge.close()
    assert [p["kind"] for p in posted] == ["error", "final"]


@pytest.mark.asyncio
async def test_missing_binary_gives_error_reply(tmp_path):
    bridge, posted = _bridge(_cfg(tmp_path, str(tmp_path / "no-grok")))
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1"))
    finally:
        await bridge.close()
    assert [p["kind"] for p in posted] == ["error"]
    assert "grok" in posted[0]["error"].lower()


@pytest.mark.asyncio
async def test_turn_timeout_gives_error_reply(tmp_path):
    stub = write_stub(tmp_path / "bin", ok_json(), sleep=30)
    bridge, posted = _bridge(_cfg(tmp_path, stub, turn_timeout=0.3))
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1"))
    finally:
        await bridge.close()
    assert [p["kind"] for p in posted] == ["error"]
    assert "exceeded" in posted[0]["error"]


@pytest.mark.asyncio
async def test_duplicate_message_id_is_skipped(tmp_path):
    bridge, posted = _bridge(_cfg(tmp_path, write_stub(tmp_path / "bin", ok_json())))
    try:
        await bridge.handle_user_message(CHANNEL, _evt("dup"))
        await bridge.handle_user_message(CHANNEL, _evt("dup"))
    finally:
        await bridge.close()
    assert [p["kind"] for p in posted] == ["final"]


# ---------------------------------------------------------------- the key
@pytest.mark.asyncio
async def test_key_read_per_turn_from_file_into_child_only(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_LOCAL_TOKEN", "local-token-must-not-reach-grok")
    d = tmp_path / "bin"
    cfg = _cfg(tmp_path, write_stub(d, ok_json()))
    bridge, _ = _bridge(cfg)
    try:
        await bridge.handle_user_message(CHANNEL, _evt("m1"))
        assert "XAI_API_KEY" not in dumped_env(d), "no key file, no key"
        Path(cfg.key_file).write_text(f"XAI_API_KEY={KEY}\n")
        await bridge.handle_user_message(CHANNEL, _evt("m2"))
        child = dumped_env(d)
        assert child["XAI_API_KEY"] == KEY, "a rotated key is used on the next turn"
        assert "TAOS_LOCAL_TOKEN" not in child
    finally:
        await bridge.close()
    import os
    assert KEY not in os.environ.get("XAI_API_KEY", ""), "the bridge's own env never holds the key"


def test_config_from_env(monkeypatch):
    for k, v in {"TAOS_BRIDGE_URL": "http://taos.test/", "TAOS_AGENT_NAME": "g",
                 "TAOS_LOCAL_TOKEN": "t", "GROK_MODEL": "grok-build"}.items():
        monkeypatch.setenv(k, v)
    cfg = BridgeConfig.from_env()
    assert cfg.bridge_url == "http://taos.test"
    assert cfg.workspace == "/root/grok-work"
    assert cfg.key_file == "/root/.config/taos/grok.env"
    assert cfg.model == "grok-build"
    assert cfg.turn_timeout == 1800.0


# ---------------------------------------------------------------- concurrency
@pytest.mark.asyncio
async def test_same_conversation_turns_run_one_at_a_time(tmp_path):
    stub = write_stub(tmp_path / "bin", ok_json(), sleep=0.4)
    bridge, posted = _bridge(_cfg(tmp_path, stub))
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    try:
        await asyncio.gather(bridge.handle_user_message(CHANNEL, _evt("a", "th")),
                             bridge.handle_user_message(CHANNEL, _evt("b", "th")))
    finally:
        await bridge.close()
    assert loop.time() - t0 >= 0.8, "same-conversation turns overlapped"
    assert [p["kind"] for p in posted] == ["final", "final"]
    assert bridge._conversations.locks == {}


# ---------------------------------------------------------------- the gate
def _gate_env(monkeypatch):
    jwt = "eyJhbGciOiJFRFBTQSJ9." + base64.urlsafe_b64encode(
        json.dumps({"sub": "can-42"}).encode()).decode().rstrip("=") + ".sig"
    for k, v in {"TAOS_BRIDGE_URL": "http://taos.test", "TAOS_AGENT_NAME": "grok-agent",
                 "TAOS_LOCAL_TOKEN": "local", "TAOS_AGENT_TOKEN": jwt}.items():
        monkeypatch.setenv(k, v)


class _Bus:
    def __init__(self, decision):
        self.decision = decision

    def __call__(self, method, url, headers, body):
        if method == "POST":
            return 200, {"request_id": "req-1", "status": "pending"}
        return 200, {"id": "req-1", "status": self.decision, "deny_reason": ""}


def _stop_after(n):
    c = {"i": 0}

    def sleep(_s):
        c["i"] += 1
        if c["i"] >= n:
            raise GateStop()
    return sleep


@pytest.mark.asyncio
async def test_bridge_stays_offline_while_gate_pending(monkeypatch, tmp_path):
    _gate_env(monkeypatch)
    with patch.object(bridge_main, "GrokBridge") as gb:
        await bridge_main._amain(gate_http=_Bus("pending"), gate_sleep=_stop_after(2),
                                 gate_state_dir=tmp_path)
    gb.assert_not_called()
    assert json.loads((tmp_path / "kilo-identity.json").read_text())["online"] is False


@pytest.mark.asyncio
async def test_gate_approval_lets_bridge_connect(monkeypatch, tmp_path):
    _gate_env(monkeypatch)
    with patch.object(bridge_main, "GrokBridge") as gb:
        gb.return_value.run_forever = AsyncMock()
        gb.return_value.close = AsyncMock()
        await bridge_main._amain(gate_http=_Bus("accepted"), gate_sleep=_stop_after(99),
                                 gate_state_dir=tmp_path)
    gb.assert_called_once()
    gb.return_value.run_forever.assert_awaited_once()
    status = json.loads((tmp_path / "kilo-identity.json").read_text())
    assert status["state"] == "approved" and status["online"] is True


# ---------------------------------------------------------------- package shape
VENDORED = ("convlock.py", "dedup.py", "identity_gate.py", "taos_client.py")


@pytest.mark.parametrize("name", VENDORED)
def test_vendored_modules_match_kilo_bridge(name):
    """The bridge package is pushed self-contained, so the shared modules are
    vendored; they must stay byte-identical to kilo_bridge's copies."""
    ours = (BRIDGE_DIR / name).read_text(encoding="utf-8")
    theirs = (KILO_BRIDGE_DIR / name).read_text(encoding="utf-8")
    assert ours == theirs, f"{name} drifted from kilo_bridge/{name}"


def test_bridge_modules_small_and_stdlib_or_httpx_only():
    modules = sorted(BRIDGE_DIR.glob("*.py"))
    assert {"main.py", "config.py", "grok_cli.py", "events.py"} <= {m.name for m in modules}
    import ast

    for path in modules:
        text = path.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 200, f"{path.name} over 200 lines"
        if path.name == "identity_gate.py":
            continue  # vendored: its tinyagentos import is the repo-checkout fallback
        for node in ast.walk(ast.parse(text)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            assert not any(m.startswith("tinyagentos") for m in mods), (
                f"{path.name} imports the controller package; the container has none")

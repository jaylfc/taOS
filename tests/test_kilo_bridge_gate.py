"""Wire the #4705 bus-approval gate into the Kilo bridge.

The bridge must not connect to taOS before the owner approves the agent's
bus scopes: while the gate is pending, denied or credential-less the bridge
stays offline and the gate's status file says so. Once approved it connects
exactly as before. Identity comes from the deploy-time TAOS_AGENT_TOKEN
(canonical id = its sub claim, or TAOS_AGENT_CANONICAL_ID when set), which
the identity modules persist as a 0600 bus.token for restarts.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / "tinyagentos" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from kilo_bridge import main as bridge_main  # noqa: E402
from kilo_bridge.identity_gate import resolve_identity  # noqa: E402
from kilo_identity.bus_gate import GateStop  # noqa: E402

INSTALL_KILO = REPO_ROOT / "tinyagentos" / "scripts" / "install_kilo.sh"

JWT = "eyJhbGciOiJFRFBTQSJ9." + base64.urlsafe_b64encode(
    json.dumps({"sub": "can-42"}).encode()
).decode().rstrip("=") + ".sig"


def _env(monkeypatch, **over) -> None:
    env = {
        "TAOS_BRIDGE_URL": "http://taos.test",
        "TAOS_AGENT_NAME": "kilo-agent",
        "TAOS_LOCAL_TOKEN": "local-token",
        "TAOS_AGENT_TOKEN": JWT,
    }
    env.update(over)
    for key, value in env.items():
        monkeypatch.setenv(key, value)


class FakeBus:
    """Stands in for the taOS controller scope-request endpoints."""

    def __init__(self, decision="pending", reason=""):
        self.decision, self.reason = decision, reason
        self.calls: list[tuple[str, str]] = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        if method == "POST":
            return 200, {"request_id": "req-1", "status": "pending"}
        return 200, {"id": "req-1", "status": self.decision, "deny_reason": self.reason}


def _stopper(limit):
    """Injected sleep that ends the gate wait after *limit* polls."""
    count = {"i": 0}

    def sleep(_s):
        count["i"] += 1
        if count["i"] >= limit:
            raise GateStop()

    return sleep


def _status(tmp_path) -> dict:
    return json.loads((tmp_path / "kilo-identity.json").read_text())


# ---------------------------------------------------------------------------
# The bridge stays offline while the gate is not approved
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_bridge_stays_offline_while_gate_pending(monkeypatch, tmp_path):
    """Pending approval: no taOS connection, status file says pending."""
    _env(monkeypatch)
    with patch.object(bridge_main, "KiloBridge") as kb:
        await bridge_main._amain(gate_http=FakeBus("pending"),
                                 gate_sleep=_stopper(2), gate_state_dir=tmp_path)
    kb.assert_not_called()
    status = _status(tmp_path)
    assert status["state"] == "pending" and status["online"] is False


@pytest.mark.asyncio
async def test_bridge_stays_offline_while_gate_denied(monkeypatch, tmp_path):
    """Denied by the owner: still offline, the deny reason is surfaced."""
    _env(monkeypatch)
    with patch.object(bridge_main, "KiloBridge") as kb:
        await bridge_main._amain(gate_http=FakeBus("refused", "not this one"),
                                 gate_sleep=_stopper(2), gate_state_dir=tmp_path)
    kb.assert_not_called()
    status = _status(tmp_path)
    assert status["state"] == "denied" and status["online"] is False
    assert "not this one" in status["message"]


@pytest.mark.asyncio
async def test_bridge_stays_offline_without_identity(monkeypatch, tmp_path):
    """No registry token: offline with a no_credentials status, no connection."""
    _env(monkeypatch, TAOS_AGENT_TOKEN="")
    with patch.object(bridge_main, "KiloBridge") as kb:
        await bridge_main._amain(gate_http=FakeBus(), gate_sleep=_stopper(1),
                                 gate_state_dir=tmp_path)
    kb.assert_not_called()
    assert _status(tmp_path)["state"] == "no_credentials"


@pytest.mark.asyncio
async def test_bridge_surfaces_the_gate_status_file_while_offline(
    monkeypatch, tmp_path, caplog
):
    """While offline the bridge journals what the gate's status file says
    (state + message + path), so the journal alone explains the offline."""
    _env(monkeypatch)
    with caplog.at_level(logging.INFO):
        with patch.object(bridge_main, "KiloBridge") as kb:
            await bridge_main._amain(gate_http=FakeBus("pending"),
                                     gate_sleep=_stopper(2), gate_state_dir=tmp_path)
    kb.assert_not_called()
    surfaced = [r.getMessage() for r in caplog.records if "kilo-identity.json" in r.getMessage()]
    assert surfaced, f"the offline bridge never surfaced the status file: {caplog.messages}"
    assert "waiting for approval" in surfaced[0]


@pytest.mark.asyncio
async def test_gate_approval_lets_bridge_connect(monkeypatch, tmp_path):
    """Approved: the gate returns and the bridge connects as before."""
    _env(monkeypatch)
    fake_bridge = AsyncMock()
    with patch.object(bridge_main, "KiloBridge", return_value=fake_bridge):
        await bridge_main._amain(gate_http=FakeBus("accepted"),
                                 gate_sleep=_stopper(99), gate_state_dir=tmp_path)
    fake_bridge.run_forever.assert_awaited_once()
    status = _status(tmp_path)
    assert status["state"] == "approved" and status["online"] is True


# ---------------------------------------------------------------------------
# Identity resolution (pure)
# ---------------------------------------------------------------------------

def test_resolve_identity_reads_token_and_sub_claim():
    token, cid = resolve_identity({"TAOS_AGENT_TOKEN": JWT})
    assert token == JWT and cid == "can-42"


def test_resolve_identity_env_canonical_id_wins():
    token, cid = resolve_identity({"TAOS_AGENT_TOKEN": JWT,
                                   "TAOS_AGENT_CANONICAL_ID": "can-env"})
    assert cid == "can-env"


def test_resolve_identity_without_token_is_empty():
    token, cid = resolve_identity({})
    assert token == "" and cid == ""


def test_resolve_identity_non_jwt_token_has_no_cid():
    token, cid = resolve_identity({"TAOS_AGENT_TOKEN": "plain-opaque-token"})
    assert token == "plain-opaque-token" and cid == ""


def _jwt(sub: str) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"sub": sub}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJFRFBTQSJ9.{payload}.sig"


@pytest.mark.asyncio
async def test_gate_derives_cid_from_the_token_it_authenticates_with(tmp_path):
    """A persisted bus.token whose sub differs from the env token: the gate
    must file the scope request under the canonical id of the token it will
    actually authenticate with (the persisted one), never a mismatched id."""
    from kilo_bridge.identity_gate import wait_for_bus_approval
    from kilo_identity.token_store import save_token

    save_token(tmp_path, _jwt("file-id"))
    seen_urls: list[str] = []

    def capturing_bus(method, url, headers, body):
        seen_urls.append(url)
        if method == "POST":
            return 200, {"request_id": "req-1", "status": "pending"}
        return 200, {"id": "req-1", "status": "pending"}

    env = {"TAOS_AGENT_TOKEN": _jwt("env-id")}  # no TAOS_AGENT_CANONICAL_ID
    result = await wait_for_bus_approval(
        bridge_url="http://taos.test", state_dir=tmp_path, env=env,
        http=capturing_bus, sleep=_stopper(1),
    )
    assert result is False
    assert seen_urls, "the gate never called the controller"
    assert any("/registry/file-id/" in u for u in seen_urls), (
        f"scope request filed under the wrong canonical id: {seen_urls}"
    )
    assert not any("/registry/env-id/" in u for u in seen_urls)


# ---------------------------------------------------------------------------
# Installer: the identity reaches the bridge unit without leaking
# ---------------------------------------------------------------------------

def test_install_script_hands_identity_to_bridge_unit():
    """The unit reads a 0600 bridge.env; the token is never baked into it."""
    text = INSTALL_KILO.read_text(encoding="utf-8")
    assert "EnvironmentFile=-/root/.config/taos/bridge.env" in text, (
        "the bridge unit must read the identity from bridge.env"
    )
    assert "Environment=TAOS_AGENT_TOKEN" not in text, (
        "the registry token must never be baked into the unit file"
    )
    assert "chmod 600" in text, "bridge.env must be written 0600"
    assert not re.search(r"echo[^\n]*TAOS_AGENT_TOKEN", text), (
        "the installer must never echo the identity token"
    )
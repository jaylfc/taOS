"""Kilo bus identity (card tsk-phh4no): the agent stays offline until the
owner approves; denied or pending shows a clear status; token never logged."""
from __future__ import annotations

import json
import logging
import stat

import pytest

from tinyagentos.scripts.kilo_identity import bus_gate, token_store
from tinyagentos.scripts.kilo_identity.bus_gate import BusGate, GateStop

JWT = "eyJhbGciOi.AGENTTOKENBODY.sig"
CID = "can-123"


class FakeBus:
    """Stands in for the taOS controller scope-request endpoints."""

    def __init__(self, decision="pending", reason=""):
        self.decision, self.reason = decision, reason
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers))
        assert headers["Authorization"] == f"Bearer {JWT}"
        if method == "POST":
            return 200, {"request_id": "req-1", "status": "pending"}
        return 200, {"id": "req-1", "status": self.decision, "deny_reason": self.reason,
                     "granted_scopes": ["a2a_send", "a2a_receive", "chat_session"]
                     if self.decision == "accepted" else None}


def _stopper(limit):
    n = {"i": 0}

    def sleep(_s):
        n["i"] += 1
        if n["i"] >= limit:
            raise GateStop()

    return sleep


def _gate(tmp_path, bus, token=JWT, sleeps=3):
    return BusGate(base_url="http://c", canonical_id=CID, token=token,
                   state_dir=tmp_path, http=bus, sleep=_stopper(sleeps))


def _status(tmp_path):
    return json.loads((tmp_path / "kilo-identity.json").read_text())


def test_pending_request_keeps_agent_offline_with_status(tmp_path):
    with pytest.raises(GateStop):
        _gate(tmp_path, FakeBus("pending")).wait_for_approval()
    s = _status(tmp_path)
    assert s["state"] == "pending" and s["online"] is False
    assert "approval" in s["message"].lower()


def test_denied_identity_keeps_agent_offline_with_status(tmp_path):
    with pytest.raises(GateStop):
        _gate(tmp_path, FakeBus("refused", "not this one")).wait_for_approval()
    s = _status(tmp_path)
    assert s["state"] == "denied" and s["online"] is False
    assert "denied" in s["message"].lower() and "not this one" in s["message"]


def test_approval_lets_the_agent_online_and_says_so(tmp_path):
    assert _gate(tmp_path, FakeBus("accepted")).wait_for_approval() is True
    s = _status(tmp_path)
    assert s["state"] == "approved" and s["online"] is True


def test_missing_token_stays_offline_with_status(tmp_path):
    with pytest.raises(GateStop):
        _gate(tmp_path, FakeBus(), token="").wait_for_approval()
    assert _status(tmp_path)["state"] == "no_credentials"


def test_controller_unreachable_is_reported_not_approved(tmp_path):
    def down(*a):
        raise OSError("connection refused")

    with pytest.raises(GateStop):
        _gate(tmp_path, down).wait_for_approval()
    s = _status(tmp_path)
    assert s["online"] is False and s["state"] == "unreachable"


def test_existing_request_is_reused_after_restart(tmp_path):
    with pytest.raises(GateStop):
        _gate(tmp_path, FakeBus("pending")).wait_for_approval()
    bus2 = FakeBus("accepted")
    assert _gate(tmp_path, bus2).wait_for_approval() is True
    assert not [c for c in bus2.calls if c[0] == "POST"]


def test_expired_request_is_cleared_and_refiled(tmp_path):
    bus = FakeBus("expired")
    gate = _gate(tmp_path, bus)
    assert gate.check_once() == "pending"
    s = _status(tmp_path)
    assert s["online"] is False and "expired" in s["message"].lower()
    assert bus_gate.status_file.load_request_id(tmp_path) == ""
    assert len([c for c in bus.calls if c[0] == "POST"]) == 1

    # The next check files a fresh request instead of polling the dead id.
    bus.decision = "pending"
    assert gate.check_once() == "pending"
    assert len([c for c in bus.calls if c[0] == "POST"]) == 2
    assert bus_gate.status_file.load_request_id(tmp_path) == "req-1"


def test_token_never_in_status_file_or_logs(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(GateStop):
        _gate(tmp_path, FakeBus("refused", "no")).wait_for_approval()
    _gate(tmp_path, FakeBus("accepted")).wait_for_approval()
    assert JWT not in caplog.text
    for p in tmp_path.iterdir():
        assert JWT not in p.read_text()


def test_token_store_is_0600_and_atomic(tmp_path):
    p = token_store.save_token(tmp_path, JWT)
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert token_store.load_token(tmp_path, env={}) == JWT
    assert [x.name for x in tmp_path.iterdir()] == [p.name]


def test_token_store_falls_back_to_env_then_persists(tmp_path):
    assert token_store.load_token(tmp_path, env={"TAOS_AGENT_TOKEN": JWT}) == JWT
    assert stat.S_IMODE((tmp_path / token_store.TOKEN_FILE).stat().st_mode) == 0o600


def test_requests_only_bus_scopes():
    assert set(bus_gate.BUS_SCOPES) == {"a2a_send", "a2a_receive", "chat_session"}

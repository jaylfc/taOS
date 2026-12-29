"""Dead-man holder prefix guard and non-UTF-8 body handling in ServiceGate."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from tinyagentos.worker.service_gate import GateRequest, ServiceGate
from tinyagentos.worker.service_manifest import ServiceManifest

PIN = "ab" * 32


def _make_gate(tmp_path, holder: str | None, calls: list, *, pin: str = PIN) -> ServiceGate:
    tok = tmp_path / "tok"
    tok.write_text("t", encoding="utf-8")
    manifest = ServiceManifest.from_dict({
        "id": "svc-a",
        "label": "A",
        "kind": "comfyui",
        "local": {"url": "http://127.0.0.1:18000"},
        "ctl": {"local": "http://127.0.0.1:18001", "token_file": str(tok), "hold_grace_s": 60},
    })

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, req.content))
        if req.url.path == "/engine/status":
            return httpx.Response(200, json={"holder": holder, "op": None})
        return httpx.Response(200, json={"ok": True})

    return ServiceGate(
        [manifest],
        worker_name="w",
        controller_fingerprint=pin,
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.parametrize("holder", ["local-app", "cdcdcdcdcdcdcdcd:job1", None])
def test_deadman_never_releases_foreign_or_empty_holder(tmp_path, holder):
    calls: list = []
    asyncio.run(_make_gate(tmp_path, holder, calls).on_link_down_for(61))
    assert calls, "dead-man sweep should query /engine/status"
    assert not [c for c in calls if c[0] == "POST"], calls


def test_deadman_no_action_when_unpinned(tmp_path):
    calls: list = []
    asyncio.run(_make_gate(tmp_path, PIN[:16] + ":job1", calls, pin="").on_link_down_for(61))
    assert not [c for c in calls if c[0] == "POST"], calls


def test_deadman_releases_own_prefixed_holder(tmp_path):
    calls: list = []
    asyncio.run(_make_gate(tmp_path, PIN[:16] + ":job1", calls).on_link_down_for(61))
    assert [c for c in calls if c[1] == "/engine/unload"]


def test_read_holder_non_utf8_body_returns_client_error(tmp_path):
    resp = asyncio.run(
        _make_gate(tmp_path, None, []).handle(
            GateRequest(1, "POST", "svc-a", "/engine/load", body=b"\xff\xfe")
        )
    )
    assert 400 <= resp.status < 500

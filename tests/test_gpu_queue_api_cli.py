"""GPU queue API, second half: taosctl verbs and the live get_broker path (split for size)."""
from __future__ import annotations

import pytest

from helpers.gpu_queue_fakes import COMFY


# -- taosctl -------------------------------------------------------------------------
class _FakeClient:
    def __init__(self):
        self.calls, self.base_url, self.token = [], "http://x", "t"

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return {"ok": True}

    def post(self, path, body=None, params=None, **kw):
        self.calls.append(("POST", path, body))
        return {"ok": True}

    def put(self, path, body=None, json=None):
        self.calls.append(("PUT", path, body if body is not None else json))
        return {"ok": True}


def test_taosctl_gpu_queue_commands(monkeypatch):
    from tinyagentos.cli.taosctl import __main__ as cli_main

    def run(argv):
        fake = _FakeClient()
        monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
        assert cli_main.main(argv) == 0
        return fake.calls

    assert run(["gpu", "jobs", "--state", "queued", "--limit", "5"]) == \
        [("GET", "/api/gpu/jobs", {"state": "queued", "limit": 5})]
    assert run(["gpu", "bump", "abc", "--priority", "-2"]) == [("POST", "/api/gpu/jobs/abc/bump", {"priority": -2})]
    assert run(["gpu", "bump", "abc", "--band", "3"]) == [("POST", "/api/gpu/jobs/abc/bump", {"band": 3})]
    assert run(["gpu", "devices"]) == [("GET", "/api/gpu/devices", None)]
    assert run(["gpu", "config", "get"]) == [("GET", "/api/gpu/queue/config", None)]
    assert run(["gpu", "config", "set", "--max-wait-s", "600"]) == \
        [("PUT", "/api/gpu/queue/config", {"max_wait_s": 600})]


# -- the live path: get_broker builds the broker from config, labels and stored settings
@pytest.mark.asyncio
async def test_get_broker_from_config_uses_registry_and_stored_settings(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tinyagentos.gpu_broker.queue_store import QueueStore
    from tinyagentos.gpu_broker.service import get_broker

    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    await qs.set_config({"max_wait_s": 321, "baseline_margin_mb": 111})
    server = {"gpu_engines": [{"name": "pics", "kind": "comfyui", "url": COMFY, "gpu": "0", "label": "Pictures"}]}
    state = SimpleNamespace(config=SimpleNamespace(server=server), gpu_queue_store=qs, data_dir=tmp_path,
                            chat_messages=None, chat_channels=None, chat_hub=None, secrets=None)
    app = SimpleNamespace(state=state)
    broker = await get_broker(app)
    try:
        assert broker is not None and broker.image_engine == "pics"  # no engine name assumed
        assert broker.label_for("pics") == "Pictures"
        assert broker.qcfg.max_wait_s == 321 and broker.t.baseline_margin_mb == 111
    finally:
        await broker.stop()

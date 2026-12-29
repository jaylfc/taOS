"""The worker carries messages between the controller and the helper."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import logging
import time
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tinyagentos.hub import identity
from tinyagentos.worker import collector_provision as cp

_KEY = Ed25519PrivateKey.generate()
_PUB = _KEY.public_key().public_bytes(
    serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
_PIN = identity.fingerprint(_PUB)


def _helper_world(root):
    spec = importlib.util.spec_from_file_location(
        "collector_helper_world", Path(__file__).with_name("test_helper.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.World(root)


@pytest.fixture(autouse=True)
def root_key(tmp_path, monkeypatch):
    """What the root step leaves: the controller's key, readable by the worker."""
    path = tmp_path / "hub.pub"
    path.write_text(_PUB + "\n")
    monkeypatch.setattr(cp, "HUB_KEY_FILE", path)
    return path



class Controller:
    def __init__(self, containers=("leads", "work"), **over):
        self.asked: list[httpx.Request] = []
        self.containers = containers
        self.over = over
        self.unchanged: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        body = json.loads(request.content)
        if request.url.path == cp.LIST_PATH:
            listed = json.dumps({
                "worker": "box", "nonce": body["nonce"], "expires": int(time.time()) + 300,
                "server_cert_fingerprint": "a" * 64, "tls_port": 6443,
                "containers": [{"id": f"ac-{n}", "name": n} for n in self.containers],
                **self.over})
            return httpx.Response(200, json={
                "body": listed, "hub_pubkey": _PUB,
                "signature": _KEY.sign(b"taos-collector-answer-v1\n" + listed.encode()).hex()})
        if body["id"] in self.unchanged:
            return httpx.Response(200, json={"unchanged": True})
        return httpx.Response(200, json={
            "order": "o-" + body["id"], "signature": "s", "content": "c", "hub_pubkey": _PUB})


class Helper:
    def __init__(self, broken=()):
        self.calls: list[tuple[str, dict]] = []
        self.broken = broken

    async def __call__(self, action, payload):
        self.calls.append((action, payload))
        if payload.get("id") in self.broken:
            raise cp.HelperError("stopped")
        return {"instance_uuid": "u-1", "file_sha256": ""} if action == "state" else {"ok": True}


async def _round(controller, helper, **kwargs):
    return await cp.provision_once(
        "http://controller:6969", "box", b"k" * 32,
        helper=helper, transport=httpx.MockTransport(controller), **kwargs)


@pytest.mark.asyncio
async def test_each_listed_container_is_supplied_over_the_secure_port():
    controller, helper = Controller(), Helper()
    assert await _round(controller, helper) == 2
    assert [str(r.url) for r in controller.asked[1:]] == [
        "https://controller:6443" + cp.GET_PATH] * 2
    assert all("x-taos-signature" in r.headers for r in controller.asked)
    assert [a for a, _ in helper.calls] == ["state", "put", "state", "put"]
    assert helper.calls[1][1] == {"order": "o-ac-leads", "signature": "s", "content": "c"}
    sent = json.loads(controller.asked[1].content)
    assert (sent["instance_uuid"], sent["file_sha256"]) == ("u-1", "")


@pytest.mark.asyncio
async def test_a_file_that_is_right_is_left_alone():
    controller, helper = Controller(), Helper()
    controller.unchanged = {"ac-leads", "ac-work"}
    assert await _round(controller, helper) == 0
    assert [a for a, _ in helper.calls] == ["state", "state"]


@pytest.mark.asyncio
async def test_one_container_that_fails_does_not_stop_the_others():
    helper = Helper(broken=("ac-leads",))
    assert await _round(Controller(), helper) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("over", [{"worker": "other"}, {"nonce": "old"}, {"expires": 1}])
async def test_only_the_answer_to_this_request_counts(over):
    controller, helper = Controller(**over), Helper()
    with pytest.raises(ValueError):
        await _round(controller, helper)
    assert helper.calls == [] and len(controller.asked) == 1


@pytest.mark.asyncio
async def test_a_list_from_another_key_is_not_followed(tmp_path):
    """The root helper checks the list against the root-owned key, and nothing
    goes to the credential route before it has."""
    (tmp_path / "w").mkdir()
    world = _helper_world(tmp_path / "w")
    world.helper.now = time.time
    controller = Controller()

    async def helper(action, payload):
        try:
            return getattr(world.helper, action)(payload)
        except world.helper.Refused as exc:
            raise cp.HelperError(str(exc)) from None

    problems = {}
    assert await _round(controller, helper, problems=problems) == 0
    assert [r.url.path for r in controller.asked] == [cp.LIST_PATH]
    assert "signature" in problems["leads"] and world.calls() == []


@pytest.mark.asyncio
async def test_a_bad_certificate_fingerprint_does_not_end_the_worker():
    with pytest.raises(ValueError):
        await _round(Controller(server_cert_fingerprint="nonsense"), Helper())


@pytest.mark.asyncio
async def test_a_write_that_keeps_failing_is_tried_less_often(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(cp, "_monotonic", lambda: clock[0])

    class FullDisk(Helper):
        async def __call__(self, action, payload):
            self.calls.append((action, payload))
            if action == "put":
                raise cp.HelperError("disk full")
            return {"instance_uuid": "u-1", "file_sha256": ""}

    controller, helper, backoff, tried = Controller(containers=("leads",)), FullDisk(), {}, []
    for minute in range(40):
        clock[0] = 1000.0 + 60 * minute
        before = len(helper.calls)
        problems = {}
        await _round(controller, helper, backoff=backoff, problems=problems)
        assert "disk full" in problems["leads"]  # shown while waiting too
        if len(helper.calls) != before:
            tried.append(minute)
    assert tried[:4] == [0, 1, 3, 7] and max(b - a for a, b in zip(tried, tried[1:])) == 15


async def _loop(monkeypatch, tmp_path, helper_there=True, pin=None, key=b"k", rounds=0.08, at_least=0):
    """Runs for *rounds* seconds, and on until it asked *at_least* so often (a busy machine is slow)."""
    asked = []

    async def round_(*args, **kwargs):
        asked.append(args)
        return 0

    (tmp_path / "helper").write_text("") if helper_there else None
    monkeypatch.setattr(cp, "provision_once", round_)
    monkeypatch.setattr(cp, "HELPER", str(tmp_path / "helper"))
    monkeypatch.setattr(cp, "INTERVAL_S", 0.01)
    monkeypatch.setattr(cp, "load_signing_key", lambda d: key)
    monkeypatch.setattr(cp, "load_pin", lambda d: pin)
    task = asyncio.ensure_future(cp.run_forever("http://c", "box", tmp_path))
    await asyncio.sleep(rounds)
    for _ in range(1000):
        if len(asked) >= at_least or task.done():
            break
        await asyncio.sleep(0.01)
    task.cancel()
    status = tmp_path / "collector-status.json"
    return asked, json.loads(status.read_text()) if status.exists() else None


@pytest.mark.asyncio
async def test_without_the_installed_helper_the_loop_asks_nobody(monkeypatch, tmp_path):
    asked, status = await _loop(monkeypatch, tmp_path, helper_there=False, pin=_PIN)
    assert asked == [] and "root step" in status["problems"][0]


@pytest.mark.asyncio
async def test_a_worker_without_a_pin_is_supplied_and_told_once(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    asked, status = await _loop(monkeypatch, tmp_path, pin=None, at_least=3)
    assert len(asked) > 2 and status["problems"] == []
    assert any("pin" in w for w in status["warnings"])
    told = [r for r in caplog.records
            if r.levelno == logging.WARNING and "controller pin" in r.getMessage()]
    assert len(told) == 1


@pytest.mark.asyncio
async def test_a_missing_package_is_a_warning(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(cp, "_have_cryptography", lambda: False)
    asked, status = await _loop(monkeypatch, tmp_path, pin=_PIN)
    assert asked and any("cryptography" in w for w in status["warnings"])
    assert any(r.levelno == logging.WARNING and "cryptography" in r.getMessage()
               for r in caplog.records)


@pytest.mark.asyncio
async def test_a_pin_for_another_controller_stops_it(monkeypatch, tmp_path):
    asked, status = await _loop(monkeypatch, tmp_path, pin="0" * 64)
    assert asked == [] and "does not match" in status["problems"][0]


@pytest.mark.asyncio
async def test_without_the_root_owned_key_it_says_so(monkeypatch, tmp_path, root_key):
    root_key.unlink()
    asked, status = await _loop(monkeypatch, tmp_path, pin=_PIN)
    assert asked == [] and "hub.pub" in status["problems"][0]

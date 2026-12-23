"""The worker's loop that keeps its containers able to start sessions."""
from __future__ import annotations

import hashlib
import json
import time

import httpx
import pytest

from .test_worker_loop import _KEY, _PUB
from tinyagentos.worker import collector_provision as cp, session_places as sp

pytestmark = pytest.mark.asyncio
AT = "https://controller:6443"
SUM = hashlib.sha256(f"{AT}\n".encode()).hexdigest()


class Controller:
    def __init__(self, *places, says=None, **over):
        self.places, self.over, self.asked, self.says = places, over, [], says or {}

    def __call__(self, request):
        body, path = json.loads(request.content), request.url.path
        self.asked.append((str(request.url), body))
        if path == cp.LIST_PATH:
            listed = {"worker": "box", "nonce": body["nonce"], "expires": int(time.time()) + 300, "server_cert_fingerprint": "a" * 64,
                                 "tls_port": 6443, "containers": [{"id": "x", "name": "x"}],
                                 "files": [{"id": f"ac-{n}", "name": n, "purposes": ["session-start"]} for n in self.places], **self.over}
            listed = json.dumps({k: v for k, v in listed.items() if v is not None})
            return httpx.Response(200, json={"body": listed, "hub_pubkey": _PUB, "signature": _KEY.sign(listed.encode()).hex()})
        status, got = self.says.get(path, (200, {"ok": True} if path == sp.RESULT_PATH else {"order": f"{path}", "signature": "s", "content": "c", "hub_pubkey": _PUB}))
        return httpx.Response(status, json=got)

    def paths(self):
        return [url.removeprefix(AT) for url, _ in self.asked[1:]]


class Helper:
    def __init__(self, program="p", address=SUM, installed=None, **answers):
        self.calls, self.program, self.address, self.answers = [], program, address, answers
        self.installed = program if installed is None else installed

    async def __call__(self, action, payload):
        self.calls.append((action, payload))
        got = self.answers.get(action, {"ok": True})
        if isinstance(got, Exception):
            raise got
        return got if action != "state" else {"instance_uuid": "u", "file_sha256": "", "helper_version": "2", "program_wanted": "p",
                                              "program_sha256": self.program, "installed_sha256": self.installed, "address_sha256": self.address}

    def did(self):
        return [a for a, _ in self.calls]


async def go(controller, helper, url="http://controller:6969", **kw):
    return await sp.supply_once(url, "box", b"k" * 32, helper=helper, transport=httpx.MockTransport(controller), **kw)


async def test_a_new_container_is_set_up_and_then_supplied():
    c, h = Controller("a"), Helper(program="")
    assert await go(c, h) == 1
    assert h.did() == ["state", "setup", "put"] and c.paths() == [sp.SETUP_PATH, sp.RESULT_PATH, sp.CREDENTIAL_PATH]
    assert h.calls[0][1]["purpose"] == "session-start" and set(h.calls[1][1]) == {"order", "signature"}
    assert c.asked[1][1]["address"] == AT and c.asked[2][1]["result"] == "ok"


async def test_a_setup_that_was_cut_off_is_done_again_and_what_runs_is_supplied():
    c, h = Controller("a", says={sp.SETUP_PATH: (429, {})}), Helper(installed="")
    problems = {}
    assert await go(c, h, problems=problems) == 0 and problems == {"a": "the controller answered 429"}
    assert h.did() == ["state", "put"] and c.paths() == [sp.SETUP_PATH, sp.CREDENTIAL_PATH]
    c.says = {}
    assert await go(c, h) == 1 and h.did()[2:] == ["state", "setup", "put"]


@pytest.mark.parametrize("status", [200, 422])
async def test_the_controller_hears_of_a_setup_the_helper_did_not_finish(status):
    c, h, problems = Controller("a", says={sp.RESULT_PATH: (status, {"ok": True})}), Helper(program="", setup=cp.HelperError("took too long")), {}
    await go(c, h, problems=problems)
    assert c.asked[2][1]["result"] == "unfinished" and problems == {"a": "took too long"}


async def test_one_that_is_in_order_is_left_alone():
    c, h = Controller("a", says={sp.CREDENTIAL_PATH: (200, {"unchanged": True})}), Helper()
    assert await go(c, h) == 0
    assert h.did() == ["state"] and c.paths() == [sp.CREDENTIAL_PATH]


async def test_a_new_address_is_written_without_a_setup():
    c, h = Controller("a", says={sp.CREDENTIAL_PATH: (200, {"unchanged": True})}), Helper(address="old")
    assert await go(c, h) == 1
    assert h.did() == ["state", "address"] and c.asked[1][1]["do"] == "address"


async def test_what_is_missing_is_reported_and_no_credential_is_made():
    c, h, problems, backoff = Controller("a"), Helper(program="", setup={"missing": "tuiui"}), {}, {}
    assert await go(c, h, problems=problems, backoff=backoff) == 0
    assert c.paths() == [sp.SETUP_PATH, sp.RESULT_PATH] and c.asked[2][1]["result"] == "tuiui"
    assert "tuiui" in problems["a"] and backoff["ac-a"]["fails"] == 1
    n = len(h.calls)
    assert await go(c, h, problems=problems, backoff=backoff) == 0 and len(h.calls) == n  # not every minute


@pytest.mark.parametrize("how", [{"says": {sp.SETUP_PATH: (429, {})}}, {"setup": cp.HelperError("x")}])
async def test_an_older_program_keeps_its_credential_when_its_update_fails(how):
    c, h, problems = Controller("a", says=how.get("says")), Helper(program="old", **{k: v for k, v in how.items() if k != "says"}), {}
    await go(c, h, problems=problems)
    assert h.did()[-1] == "put" and problems["a"]


async def test_a_container_that_left_the_list_is_left_alone():
    c, h, backoff = Controller("a", "b"), Helper(), {}
    await go(c, h, backoff=backoff)
    c.places, h.calls = ("b",), []
    await go(c, h, backoff=backoff)
    c.places = ()
    await go(c, h, backoff=backoff)
    assert [(a, p.get("id")) for a, p in h.calls] == [("state", "ac-b"), ("put", None)]


async def test_one_setup_in_a_round():
    c, h, problems, backoff = Controller("a", "b"), Helper(program=""), {}, {}
    await go(c, h, problems=problems, backoff=backoff)
    assert h.did() == ["state", "setup", "put", "state"] and "turn" in problems["b"] and "ac-b" not in backoff


async def test_one_that_fails_does_not_stop_the_others():
    c, h = Controller("a", "b"), Helper()
    real = h.__call__

    async def helper(action, payload):
        if payload.get("id") == "ac-a":
            raise cp.HelperError("stopped")
        return await real(action, payload)

    assert await go(c, helper) == 1


async def test_a_list_that_is_about_to_expire_is_not_used_further():
    c, h = Controller("a", expires=int(time.time()) + 10), Helper()
    assert await go(c, h) == 0 and h.calls == []


@pytest.mark.parametrize("over", [{"files": []}, {"files": None}])
async def test_an_older_controller_or_no_place(over):
    c, h = Controller(**over), Helper()
    assert await go(c, h) == 0 and h.calls == [] and len(c.asked) == 1


@pytest.mark.parametrize("url", ["http://127.0.0.1:6969", "http://localhost:6969", "http://[::1]:6969"])
async def test_an_address_no_container_can_reach(url):
    h = Helper()
    with pytest.raises(ValueError, match="this machine only"):
        await go(Controller("a"), h, url)
    assert h.calls == []


@pytest.mark.parametrize("version, asks", [("2\n", True), ("3", True), ("1", False), ("x", False), (None, False)])
async def test_nothing_is_asked_with_an_older_helper(tmp_path, monkeypatch, version, asks):
    if version is not None:
        (tmp_path / "version").write_text(version)
    monkeypatch.setattr(sp, "VERSION_FILE", tmp_path / "version")
    monkeypatch.setattr(cp, "_ready", lambda _dir: (b"k", [], []))
    asked = []

    async def once(*_a, **_k):
        asked.append(1)

    async def sleep(_s):
        raise KeyboardInterrupt

    monkeypatch.setattr(sp, "supply_once", once)
    monkeypatch.setattr(sp.asyncio, "sleep", sleep)
    loop = sp.run_forever("http://c", "box", tmp_path)
    with pytest.raises(KeyboardInterrupt):
        loop.send(None)
    assert bool(asked) == asks
    assert json.loads((tmp_path / sp.STATUS_FILENAME).read_text())["problems"] == ([] if asks else [sp.NEEDS_ROOT_STEP])

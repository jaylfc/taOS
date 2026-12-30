"""``{"op": "saver"}`` on the node sign-in service (tsk-ygd2aw): the kernel's
uid goes to the hub, the key comes back, and every other case is a refusal."""
from __future__ import annotations

import json
import logging

import httpx
import pytest

from tinyagentos.worker.node_signin import NodeSigninService
from tinyagentos.worker.pairing import save_signing_key

KEY = "tsaver_not-a-real-key"
HUB = "https://pi.example:6969"


def _service(tmp_path, answer, *, account="ann", hub=HUB):
    save_signing_key(tmp_path, b"k" * 32)
    seen: list[tuple[str, dict]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content)))
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer[0], json=answer[1])

    svc = NodeSigninService(hub, "taosdesktop", tmp_path, tmp_path / "s.sock",
                            account_fn=lambda uid: account,
                            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    return svc, seen


GOOD = {"key": KEY, "expires_in": 3600, "path": "/api/saver/v1/activity", "user_id": "u1"}


@pytest.mark.asyncio
async def test_the_kernels_uid_is_forwarded_and_the_key_passed_on(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    svc, seen = _service(tmp_path, (200, GOOD))
    out = await svc._reply_for(1000, {"op": "saver", "local_uid": 1001, "uid": 0})
    assert out == {**GOOD, "base_url": HUB}
    [(path, body)] = seen
    assert path == "/api/cluster/sso/node-saver"
    assert set(body) == {"local_uid", "kind", "nonce"} and body["local_uid"] == 1000
    assert KEY not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("uid,account", [(0, "root"), (999, "svc"), (65534, "nobody"), (1000, None)])
async def test_root_and_other_non_people_are_never_forwarded(tmp_path, uid, account):
    svc, seen = _service(tmp_path, (200, GOOD), account=account)
    assert await svc._reply_for(uid, {"op": "saver"}) == {"error": "unlinked"}
    assert seen == []


@pytest.mark.asyncio
@pytest.mark.parametrize("answer,code", [
    ((404, {"detail": "Not Found"}), "remote_unavailable"),
    ((401, {"error": "Authentication required"}), "remote_unavailable"),  # an old hub: not exempt
    ((200, {}), "remote_unavailable"),
    ((200, {"key": KEY}), "remote_unavailable"),
    ((200, {**GOOD, "user_id": ""}), "remote_unavailable"),
    ((200, {**GOOD, "path": "http://elsewhere/x"}), "remote_unavailable"),
    ((401, {"error": "worker_not_paired"}), "unpaired"),
    ((403, {"error": "unlinked"}), "unlinked"),
    ((403, {"error": "pending_approval"}), "pending_approval"),
    ((403, {"error": "not_opted_in"}), "not_opted_in"),
    ((403, {"error": "switched_off"}), "switched_off"),
    ((503, {"error": "unavailable"}), "remote_unavailable"),
    (httpx.ConnectError("down"), "remote_unavailable"),
])
async def test_every_other_answer_is_a_refusal_without_a_key(tmp_path, answer, code):
    svc, _ = _service(tmp_path, answer)
    assert await svc._reply_for(1000, {"op": "saver"}) == {"error": code}


@pytest.mark.asyncio
async def test_over_the_socket_the_uid_is_the_callers(tmp_path):
    import asyncio

    svc, seen = _service(tmp_path, (200, GOOD))
    svc._peer_uid = lambda sock: 1234
    await svc.start()
    try:
        reader, writer = await asyncio.open_unix_connection(str(tmp_path / "s.sock"))
        writer.write(b'{"op": "saver"}\n')
        await writer.drain()
        out = json.loads(await reader.readline())
        writer.close()
    finally:
        await svc.stop()
    assert out["key"] == KEY and seen[0][1]["local_uid"] == 1234


@pytest.mark.asyncio
@pytest.mark.parametrize("answer,code", [
    ((401, {"error": "This worker is not paired", "code": "worker_not_paired"}), "unpaired"),
    # Not a word about the key (an older hub, a clock that is off): the key may still be good.
    ((401, {"error": "Authentication required"}), "remote_unavailable"),
    ((403, {"error": "switched_off"}), "remote_unavailable"),
])
async def test_the_sign_in_op_reads_refusals_by_their_code(tmp_path, answer, code):
    """What the saver maps for itself does not change ``op session``."""
    svc, _ = _service(tmp_path, answer)
    assert await svc._reply_for(1000, {"op": "session"}) == {"error": code}


@pytest.mark.asyncio
@pytest.mark.parametrize("hub", ["https://pi.example", "http://pi.tail0.ts.net:6969", "http://100.64.0.9:6969",
                                 "http://[fd7a:115c:a1e0::9]:6969", "http://127.0.0.1:6969", "http://localhost:6969"])
async def test_a_key_is_asked_for_over_a_link_nobody_can_read(tmp_path, hub):
    svc, seen = _service(tmp_path, (200, GOOD), hub=hub)
    assert (await svc._reply_for(1000, {"op": "saver"}))["key"] == KEY and len(seen) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("hub", ["http://pi.example:6969", "http://192.168.1.9:6969", "http://pi:6969", "http://pi.local",
                                 "http://100.64.0.9.evil.example", "http://ts.net.evil.example", "http://[fd00::9]:6969",
                                 "ftp://pi.example", "http://", "http://[bad", "http://127.0.0.1:bad",
                                 "https://pi.example:99999"])
async def test_no_key_is_asked_for_in_the_clear(tmp_path, hub):
    svc, seen = _service(tmp_path, (200, GOOD), hub=hub)
    assert await svc._reply_for(1000, {"op": "saver"}) == {"error": "insecure_link"}
    assert seen == []


@pytest.mark.asyncio
async def test_the_sign_in_itself_still_works_over_plain_http(tmp_path):
    svc, seen = _service(tmp_path, (200, {"session": "s"}), hub="http://pi.example:6969")
    assert (await svc._reply_for(1000, {"op": "session"}))["session"] == "s" and len(seen) == 1

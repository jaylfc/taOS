"""A paired worker gets collector credentials for the containers in the
controller's record, and for nothing else."""
from __future__ import annotations

import hashlib
import json
import uuid

import pytest

from tinyagentos.worker.pairing import sign_request_headers

from .conftest import PLAIN, TLS, full, row

_LIST = "/api/coding-sessions/collector/credentials"
_ASKS = "/api/cluster/coding-collector/containers"
_GET = "/api/cluster/coding-collector/credential"
_UUID = "11111111-2222-3333-4444-555555555555"


async def _paired(live, name="box", by=None) -> bytes:
    store = live.app.state.cluster_pairing
    await store.manual_authorize("http://box:1", f"code-{name}", by or live.admin_id)
    key, _ = await store.manual_claim(name, f"code-{name}")
    return key


@pytest.fixture(autouse=True)
def hub_dir(tmp_path, monkeypatch):
    from tinyagentos.hub import identity

    monkeypatch.setattr(identity, "_data_dir", lambda: tmp_path)


async def _signed(live, key, path, body: dict, name="box", base=TLS):
    body = {"nonce": uuid.uuid4().hex, **body}
    raw = json.dumps(body).encode()
    async with live.anon(base) as c:
        r = await c.post(path, content=raw, headers={
            **sign_request_headers(key, name, "POST", path, raw),
            "Content-Type": "application/json"})
    r.nonce = body["nonce"]
    return r


async def _take(live, name="box", container="leads", **over):
    body = {"name": container, "project": "default", **over}
    return await live.admin.post(f"/api/cluster/workers/{name}/containers", json=body)


async def _fetch(live, key, rid, instance=_UUID, have="", **kw):
    return await _signed(
        live, key, _GET, {"id": rid, "instance_uuid": instance, "file_sha256": have}, **kw)


def _cred(r) -> str:
    assert r.status_code == 200, r.text
    return r.json()["content"].splitlines()[0]


async def _serves(live, key, **kw) -> list:
    r = await _signed(live, key, _ASKS, {}, **kw)
    return json.loads(r.json()["body"])["containers"]


async def _lines(live):
    return (await live.admin.get(_LIST)).json()["collectors"]


def _verified(answer: dict, context: bytes, field: str) -> dict:
    from tinyagentos.hub import identity

    pub = identity.public_identity()["signing_pubkey"]
    assert identity.verify_signature(pub, context + answer[field].encode(), answer["signature"])
    return json.loads(answer[field])


@pytest.mark.asyncio
async def test_a_taken_over_container_gets_a_credential_with_no_question(live):
    key = await _paired(live)
    assert (await _take(live)).status_code == 201
    r = await _signed(live, key, _ASKS, {}, base=PLAIN)
    assert r.status_code == 200, r.text
    got = _verified(r.json(), b"taos-collector-answer-v1\n", "body")
    assert (got["worker"], got["nonce"]) == ("box", r.nonce)
    assert got["server_cert_fingerprint"] and got["tls_port"]
    [record] = got["containers"]
    assert (record["name"], record["project"]) == ("leads", "default")
    r = await _fetch(live, key, record["id"])
    order = _verified(r.json(), b"taos-collector-order-v1\n", "order")
    content = r.json()["content"]
    assert order == {
        "purpose": "collector-list", "worker": "box", "pairing": order["pairing"],
        "project": "default", "container": "leads", "uuid": _UUID, "uid": 1000, "gid": 1000,
        "content_sha256": hashlib.sha256(content.encode()).hexdigest(),
        "serial": order["serial"], "expires": order["expires"], "nonce": r.nonce}
    assert order["serial"] >= 1
    assert _cred(r).startswith("taoscol_") and len(content.splitlines()) == 3
    assert (await live.sync(_cred(r), full(row()))).status_code == 200
    assert [(c["machine"], c["status"]) for c in await _lines(live)] == [("leads on box", "online")]
    assert (await live.admin.get("/api/decisions")).json()["items"] == []


@pytest.mark.asyncio
async def test_a_file_that_is_right_is_left_and_any_other_is_replaced(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    first = await _fetch(live, key, rid)
    have = hashlib.sha256(first.json()["content"].encode()).hexdigest()
    assert (await _fetch(live, key, rid, have=have)).json() == {"unchanged": True}
    second = await _fetch(live, key, rid, have="0" * 64)  # a restored snapshot
    assert (await live.sync(_cred(first), full())).status_code == 401
    assert (await live.sync(_cred(second), full())).status_code == 200
    serials = [json.loads(r.json()["order"])["serial"] for r in (first, second)]
    assert serials[1] > serials[0]


@pytest.mark.asyncio
async def test_a_request_is_good_once(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    nonce = uuid.uuid4().hex
    body = {"id": rid, "instance_uuid": _UUID, "file_sha256": "", "nonce": nonce}
    assert (await _signed(live, key, _GET, body)).status_code == 200
    assert (await _signed(live, key, _GET, body)).status_code == 409


@pytest.mark.asyncio
async def test_the_credential_is_never_given_over_plain_http(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    assert (await _fetch(live, key, rid, base=PLAIN)).status_code == 403
    assert await live.app.state.coding_live_store.container_line(rid) is None


@pytest.mark.asyncio
async def test_only_the_record_is_served(live):
    key, other = await _paired(live), await _paired(live, "other")
    rid = (await _take(live)).json()["id"]
    assert (await _fetch(live, key, "ac-nosuch")).status_code == 404
    assert (await _fetch(live, other, rid, name="other")).status_code == 404
    assert (await _fetch(live, key, rid, instance="")).status_code == 400
    assert (await _fetch(live, key, rid)).status_code == 200  # pins the uuid
    assert (await _fetch(live, bytes(32), rid)).status_code == 401
    assert (await _fetch(live, key, rid, instance="dead")).status_code == 404
    assert (await _fetch(live, key, rid)).status_code == 404  # suspended until looked at
    [line] = await _lines(live)
    assert (line["status"], line["reason"]) == ("suspended", "the instance changed")
    r = await live.admin.post(f"/api/cluster/workers/box/containers/{rid}/resume")
    assert r.status_code == 200, r.text
    assert (await _fetch(live, key, rid, instance="beef")).status_code == 200  # adopted


@pytest.mark.asyncio
async def test_a_device_is_not_a_worker(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    db = live.app.state.cluster_pairing._db
    await db.execute("UPDATE cluster_pairings SET kind = 'device'")
    await db.commit()
    assert (await _fetch(live, key, rid)).status_code == 403


@pytest.mark.asyncio
async def test_asking_again_replaces_only_its_own_line(live):
    key = await _paired(live)
    hand = await live.collector(live.admin, "leads on box")
    rid = (await _take(live)).json()["id"]
    first = _cred(await _fetch(live, key, rid))
    second = _cred(await _fetch(live, key, rid))
    assert (await live.sync(first, full())).status_code == 401
    assert (await live.sync(second, full())).status_code == 200
    ids = [c["collector_id"] for c in await _lines(live)]
    assert hand["collector_id"] in ids and len(ids) == 2


@pytest.mark.asyncio
async def test_switched_off_stays_off_until_switched_on(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    made = _cred(await _fetch(live, key, rid))
    [line] = await _lines(live)
    assert (await live.admin.delete(f"{_LIST}/{line['collector_id']}")).status_code == 200
    assert (await live.sync(made, full())).status_code == 401
    assert (await _fetch(live, key, rid)).status_code == 404
    assert await _serves(live, key) == []
    assert [(c["status"], c["container_id"]) for c in await _lines(live)] == [("off", rid)]
    r = await live.admin.post(f"/api/coding-sessions/collector/containers/{rid}/on")
    assert r.status_code == 200, r.text
    assert (await _fetch(live, key, rid)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["revoke", "block", "delete"])
async def test_a_worker_that_is_ended_takes_its_collectors(live, how):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    made = _cred(await _fetch(live, key, rid))
    if how == "delete":
        await live.admin.delete("/api/cluster/workers/box")
    else:
        assert (await live.admin.post(f"/api/cluster/workers/box/{how}")).status_code == 200
    assert await _lines(live) == []
    assert (await live.sync(made, full())).status_code == 401
    assert (await _fetch(live, key, rid)).status_code == 401


@pytest.mark.asyncio
async def test_a_new_pairing_gets_nothing_until_an_admin_says_so(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    made = _cred(await _fetch(live, key, rid))
    key = await _paired(live)  # paired again, or another machine of that name
    assert (await live.sync(made, full())).status_code == 401
    assert await _serves(live, key) == []
    assert (await _fetch(live, key, rid)).status_code == 404
    [record] = (await live.admin.get("/api/cluster/workers/box/containers")).json()["containers"]
    assert record["suspended"]
    assert [(c["status"], c["worker"]) for c in await _lines(live)] == [("suspended", "box")]
    r = await live.admin.post(f"/api/cluster/workers/box/containers/{rid}/resume")
    assert r.status_code == 200, r.text
    assert (await _fetch(live, key, rid)).status_code == 200


@pytest.mark.asyncio
async def test_no_owner_in_the_record_means_nothing(live):
    key = await _paired(live)
    store = live.app.state.app_containers
    made = await store.create(name="leads", runtime="lxc", node="box", created_by="user")
    assert (await _fetch(live, key, made["id"])).status_code == 404
    rid = (await _take(live, container="two")).json()["id"]
    await store._db.execute("UPDATE app_containers SET owner_id = 'gone' WHERE id = ?", (rid,))
    await store._db.commit()
    assert (await _fetch(live, key, rid)).status_code == 409
    assert await _lines(live) == []


@pytest.mark.asyncio
async def test_only_an_admin_takes_a_container_over(live):
    await _paired(live)
    async with live.anon() as nobody:
        r = await nobody.post("/api/cluster/workers/box/containers", json={"name": "leads"})
    assert r.status_code in (401, 403)
    assert (await _take(live, name="never-paired")).status_code == 404
    assert (await _take(live)).status_code == 201
    assert (await _take(live)).status_code == 409
    assert (await _take(live, container="bad name;")).status_code == 422
    assert (await _take(live, container="-x")).status_code == 422
    assert (await _take(live, container="root", uid=0)).status_code == 422
    assert (await _take(live, project="two")).status_code == 201  # same name, another project
    assert (await _take(live, container="a" * 63)).status_code == 201


@pytest.mark.asyncio
async def test_no_token_stands_in_for_the_signed_in_admin(live):
    await _paired(live)
    auth = live.app.state.auth
    for token in (auth.get_local_token(), auth.mint_agent_local_token("helper")):
        async with live.anon() as c:
            r = await c.post("/api/cluster/workers/box/containers", json={"name": "leads"},
                             headers={"Authorization": f"Bearer {token}"})
        assert r.status_code in (401, 403), r.text


@pytest.mark.asyncio
async def test_the_instance_uuid_is_hex_and_dashes(live):
    key = await _paired(live)
    assert (await _take(live, instance_uuid="x y;")).status_code == 422
    rid = (await _take(live)).json()["id"]
    assert (await _fetch(live, key, rid, instance="not a uuid")).status_code == 400


@pytest.mark.asyncio
async def test_a_credential_ends_with_its_owner(live):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    made = _cred(await _fetch(live, key, rid))
    store = live.app.state.app_containers
    await store._db.execute("UPDATE app_containers SET owner_id = 'gone' WHERE id = ?", (rid,))
    await store._db.commit()
    assert (await live.sync(made, full())).status_code == 401


@pytest.mark.asyncio
async def test_a_step_that_fails_leaves_no_credential_and_can_be_retried(live, monkeypatch):
    key = await _paired(live)
    rid = (await _take(live)).json()["id"]
    records = live.app.state.app_containers

    async def broken(container_id):
        raise OSError("disk")

    with monkeypatch.context() as m:
        m.setattr(records, "next_serial", broken)
        with pytest.raises(OSError):
            await _fetch(live, key, rid)
    assert [c["status"] for c in await _lines(live)] == ["setting_up"]
    assert (await _fetch(live, key, rid)).status_code == 200

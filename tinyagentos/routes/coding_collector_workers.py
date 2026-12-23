"""Containers on a paired worker get their coding sessions collector with no
question: the pairing is the consent. Which containers is the controller's
record, never anything a container says about itself."""
from __future__ import annotations

import hashlib
import re
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from tinyagentos.cluster.worker_auth import _HMACError, require_worker_hmac
from tinyagentos.coding_live import orders
from tinyagentos.coding_live import store as live_store
from tinyagentos.coding_live.containers import (
    end_container, key_fingerprint, owner_of, suspended,
)
from tinyagentos.coding_live.container_lines import RENEW_S
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.routes.auth import _require_admin
from tinyagentos.routes.coding_collectors import _no_port, _pin, signed_in_person
from tinyagentos.session_orders.places import files_for, settle_all, with_room

router = APIRouter(tags=["coding-sessions"])

_WORKER = "/api/cluster/coding-collector"
_RECORDS = "/api/cluster/workers/{name}/containers"
_NAME = r"^[A-Za-z0-9][A-Za-z0-9-]{0,62}$"
_UUID = r"^[0-9a-fA-F-]{1,64}$"
_ORDER_LIVES = 300  # seconds


class TakeOver(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=_NAME)
    project: str = Field(default="default", pattern=_NAME)
    uid: int = Field(default=1000, ge=1, le=2**32 - 2)
    gid: int = Field(default=1000, ge=1, le=2**32 - 2)
    instance_uuid: str = Field(default="", pattern=r"^[0-9a-fA-F-]{0,64}$")


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nonce: str = Field(pattern=r"^[0-9a-f]{16,64}$")


class Fetch(Ask):
    id: str = Field(min_length=1, max_length=64)
    instance_uuid: str = Field(pattern=_UUID)
    file_sha256: str = Field(pattern=r"^([0-9a-f]{64})?$")


def _refuse(error: str, status: int) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status)


async def _worker(request: Request, model):
    """``(name, key, body)`` of a signed request seen for the first time, or
    the refusal."""
    try:
        await require_worker_hmac(request)
    except _HMACError as exc:
        return exc.response
    name = request.state.hmac_worker_name
    state = request.app.state
    key = await state.cluster_pairing.get_signing_key(name)
    listed = state.cluster_manager.get_worker(name)
    # The root helper takes only names of this shape.
    if key is None or not re.fullmatch(_NAME, name) \
            or await state.cluster_pairing.get_kind(name) != "worker" \
            or getattr(listed, "kind", "worker") == "device":
        return _refuse("only a paired worker can do this", 403)
    try:
        body = model.model_validate_json(await request.body())
    except ValueError:
        return _refuse("the request body is not as expected", 400)
    if not await state.coding_live_store.use_nonce(name, body.nonce):
        return _refuse("this request was already used", 409)
    return name, key, body


@router.post(_WORKER + "/containers")
async def worker_containers(request: Request):
    """Which containers to serve, and the certificate to fetch over. Signed
    with the hub key: the worker's own key crossed plain HTTP at pairing."""
    who = await _worker(request, Ask)
    if isinstance(who, JSONResponse):
        return who
    name, key, body = who
    if (pin := _pin(request)) is None:
        return _no_port()
    records = await request.app.state.app_containers.list(node=name, runtime="lxc")
    answer = {
        "worker": name, "nonce": body.nonce, "expires": int(time.time()) + _ORDER_LIVES, **pin,
        "containers": [
            {"id": r["id"], "project": r["project"], "name": r["backend_ref"],
             "instance_uuid": r["instance_uuid"], "uid": r["uid"], "gid": r["gid"]}
            for r in records
            if not r["collector_off"] and not suspended(r, key) and r["purpose"] == "list"]}
    # A field of its own: a worker that does not know it asks for nothing more.
    answer["files"] = with_room(request.app.state, name, answer, await files_for(request.app.state, name, key))
    return orders.signed(orders.ANSWER, "body", answer)


@router.post(_WORKER + "/credential")
async def worker_credential(request: Request):
    """The order to write one recorded container's credential file, or
    ``unchanged`` when the file it has is the right one."""
    if request.url.scheme != "https":
        return _refuse("collect this over https", 403)
    who = await _worker(request, Fetch)
    if isinstance(who, JSONResponse):
        return who
    name, key, body = who
    if (pin := _pin(request)) is None:
        return _no_port()
    state = request.app.state
    records, store = state.app_containers, state.coding_live_store
    record = await records.get(body.id)
    if record is None or record["node"] != name or record["collector_off"] \
            or record["purpose"] != "list" or suspended(record, key):
        return _refuse("not a container to serve", 404)
    if not await records.pin_uuid(body.id, body.instance_uuid):
        await records.suspend(body.id, "the instance changed")
        await end_container(state, body.id)
        return _refuse("not a container to serve", 404)
    owner = owner_of(state, record)
    if not owner:
        await store.end_where("container_id", body.id)
        return _refuse("nobody who is recorded as its owner is here", 409)
    line = await store.container_line(body.id)
    pinned = f"{pin['server_cert_fingerprint']}\n{pin['tls_port']}"
    renewal = bool(line and body.file_sha256 and line["user_id"] == owner
                   and line["key_fp"] == key_fingerprint(key)
                   and body.file_sha256 in (line["file_sha"], line["prev_file_sha"]))
    current = renewal and body.file_sha256 == line["file_sha"]
    if current and line["pin"] == pinned and live_store._clock() - line["issued_at"] < RENEW_S:
        return {"unchanged": True}
    # Everything that can fail comes first; the one write is last.
    credential = store.new_credential()
    content = f"{credential}\n{pinned}\n"
    digest = hashlib.sha256(content.encode()).hexdigest()
    serial = await records.next_serial(body.id)
    record = await records.get(body.id)
    if serial is None or record is None:  # removed while this was being made
        return _refuse("not a container to serve", 404)
    order = orders.signed(orders.ORDER, "order", {
        "purpose": "collector-list", "worker": name, "pairing": key_fingerprint(key),
        "project": record["project"], "container": record["backend_ref"],
        "uuid": record["instance_uuid"], "uid": record["uid"], "gid": record["gid"],
        "content_sha256": digest, "serial": serial,
        "expires": int(time.time()) + _ORDER_LIVES, "nonce": body.nonce})

    async def allowed() -> bool:  # asked inside the write
        now = await records.get(body.id)
        return now is not None and not now["collector_off"] \
            and await state.cluster_pairing.get_signing_key(name) == key \
            and not suspended(now, key) and owner_of(state, now) == owner

    # Not while a name is being re-made: the old line would still count.
    async with records.record_lock:
        if renewal:  # the file is one this controller wrote: it works until the new one does
            outcome = await store.renew(line["collector_id"], credential, digest, pinned,
                                        held=body.file_sha256, allowed=allowed)
        else:
            outcome = await store.issue_container(
                owner, body.id, worker=name, key_fp=key_fingerprint(key),
                container=record["backend_ref"], credential=credential, file_sha=digest,
                pin=pinned, allowed=allowed)
    if outcome == "full":
        return _refuse("too many containers", 409)
    if outcome != "issued":
        return _refuse("not a container to serve", 404)
    await announce(state, owner, CHANGED, "")
    return {**order, "content": content}


def _shown(record: dict, key: bytes | None) -> dict:
    return {**record, "suspended": key is None or suspended(record, key)}


@router.get(_RECORDS)
async def list_records(name: str, request: Request):
    ok, err = _require_admin(request)
    if not ok:
        return err
    key = await request.app.state.cluster_pairing.get_signing_key(name)
    records = await request.app.state.app_containers.list(node=name)
    return {"containers": [_shown(r, key) for r in records]}


@router.post(_RECORDS, status_code=201)
async def take_over(
    name: str, body: TakeOver, request: Request, user_id: str = Depends(signed_in_person)
):
    """A signed-in admin puts a hand-made container under taOS. It is theirs."""
    ok, err = _require_admin(request)
    if not ok:
        return err
    pairing = request.app.state.cluster_pairing
    key = await pairing.get_signing_key(name)
    if key is None or await pairing.get_kind(name) != "worker":  # a device has a key too
        return _refuse("no paired worker of that name", 404)
    records = request.app.state.app_containers
    async with records.record_lock:  # one record and one owner for a name
        for r in await records.list(node=name):
            if (r["project"], r["backend_ref"]) == (body.project, body.name):
                if r["owner_id"]:
                    return _refuse("already under taOS", 409)
                given = body.model_fields_set
                await records.claim(r["id"], user_id, key_fingerprint(key),
                                    uid=body.uid if "uid" in given else None,
                                    gid=body.gid if "gid" in given else None,
                                    instance_uuid=body.instance_uuid)
                return await records.get(r["id"])
        return await records.create(
            name=body.name, runtime="lxc", node=name, backend_ref=body.name,
            project=body.project, instance_uuid=body.instance_uuid, uid=body.uid, gid=body.gid,
            owner_id=user_id, created_by="takeover",
            pairing_fp=key_fingerprint(key))


async def _record_of(request: Request, name: str, container_id: str):
    ok, err = _require_admin(request)
    if not ok:
        return err
    record = await request.app.state.app_containers.get(container_id)
    if record is None or record["node"] != name:
        return _refuse("not found", 404)
    return record


@router.delete(_RECORDS + "/{container_id}")
async def give_back(
    name: str, container_id: str, request: Request, _person: str = Depends(signed_in_person)
):
    record = await _record_of(request, name, container_id)
    if isinstance(record, JSONResponse):
        return record
    # The record first: an issue under way then finds nothing, or is ended here.
    await request.app.state.app_containers.delete(container_id)
    await end_container(request.app.state, container_id)
    return {"removed": True}


@router.post(_RECORDS + "/{container_id}/resume")
async def resume(
    name: str, container_id: str, request: Request, _person: str = Depends(signed_in_person)
):
    """Continue with this record under the worker's present pairing."""
    record = await _record_of(request, name, container_id)
    if isinstance(record, JSONResponse):
        return record
    key = await request.app.state.cluster_pairing.get_signing_key(name)
    if key is None:
        return _refuse("no paired worker of that name", 404)
    await request.app.state.app_containers.resume(container_id, key_fingerprint(key))
    await settle_all(request.app.state, worker=name)
    return {"resumed": True}


@router.post("/api/coding-sessions/collector/containers/{container_id}/on")
async def switch_on(
    container_id: str, request: Request, user_id: str = Depends(signed_in_person)
):
    records = request.app.state.app_containers
    record = await records.get(container_id)
    if record is None or owner_of(request.app.state, record) != user_id:
        return _refuse("not found", 404)
    await records.set_collector_off(container_id, False)
    await settle_all(request.app.state, worker=record["node"])
    await announce(request.app.state, user_id, CHANGED, "")
    return {"on": True}

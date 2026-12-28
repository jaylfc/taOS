"""tsk-oxo3uu: delivering the controller's grant set when something fails."""
from __future__ import annotations

import asyncio
import sqlite3
import time

import pytest

import tinyagentos.controller_service_identity as csi
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.controller_service_identity import controller_token_path

from test_service_identity_controller_bus_grant import (
    _close,
    _seed_old_install,
    _stores,
)

BOTH = {"records:write", "a2a_receive"}


async def _pass(data_dir, fail_at=None):
    """One start-up or hourly pass; returns (scopes held after it, status).

    *fail_at* breaks the real database connection at the first statement that
    contains it ("COMMIT" stands for the commit).
    """
    registry, grants, _d, keypair = await _stores(data_dir)
    if fail_at is not None:
        db = grants._db
        execute = db.execute

        async def broken_execute(sql, *args):
            if fail_at in sql:
                raise sqlite3.OperationalError("disk I/O error")
            return await execute(sql, *args)

        async def broken_commit():
            raise sqlite3.OperationalError("disk I/O error")

        if fail_at == "COMMIT":
            db.commit = broken_commit
        else:
            db.execute = broken_execute
    status = {}
    try:
        rec = await csi.ensure_controller_service_identity(
            registry=registry, grants=grants, data_dir=data_dir,
            signing_key_pem=keypair[0], user_id="user-1", status=status,
        )
        rows = await grants.list_grants(rec["canonical_id"])
        return {g["scope"] for g in rows}, status
    finally:
        await _close(registry, grants)


FAILURES = ["INTO agent_grant_deliveries", "INTO agent_grants ", "COMMIT"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_at", FAILURES)
class TestDeliveryUnderFailure:
    async def test_an_old_install_gets_all_or_nothing_and_renews_its_token(
        self, tmp_path, fail_at
    ):
        _d, keypair, rec = await _seed_old_install(tmp_path)
        old = mint_registry_token(
            rec["canonical_id"], keypair[0], principal_type="service",
            iat=int(time.time()) - csi.TOKEN_TTL_SECONDS + 60,
            exp=int(time.time()) + 60,
        )
        controller_token_path(tmp_path).write_text(old)

        scopes, status = await _pass(tmp_path, fail_at)
        assert controller_token_path(tmp_path).read_text() != old
        assert scopes == {"records:write"}
        assert status == {"status": "error", "reason": "grants_incomplete"}

        scopes, status = await _pass(tmp_path)
        assert scopes == BOTH
        assert status["status"] == "ok"

    async def test_a_new_identity_gets_no_token_before_its_full_set(
        self, tmp_path, fail_at
    ):
        with pytest.raises(sqlite3.OperationalError):
            await _pass(tmp_path, fail_at)
        assert not controller_token_path(tmp_path).exists()
        assert (await _pass(tmp_path))[0] == BOTH
        assert controller_token_path(tmp_path).exists()


@pytest.mark.asyncio
async def test_a_delivery_keeps_the_limits_of_a_grant_that_exists(tmp_path):
    registry, grants, _d, _k = await _stores(tmp_path)
    try:
        until = "2099-01-01T00:00:00+00:00"
        await grants.add_grant("c1", "a2a_receive", expires_at=until)
        await grants.deliver_set_once("c1", "set", ("records:write", "a2a_receive"))
        rows = {g["scope"]: g["expires_at"] for g in await grants.list_grants("c1")}
        assert rows == {"records:write": None, "a2a_receive": until}
        assert len(await grants.list_grants("c1")) == 2
    finally:
        await _close(registry, grants)


@pytest.mark.asyncio
@pytest.mark.parametrize("reader", ["list_active_grants", "list_grants"])
async def test_a_reader_never_sees_a_delivery_that_is_rolled_back(tmp_path, reader):
    """The grants feed is read while a delivery stands before its commit, and
    that commit fails."""
    registry, grants, _d, _k = await _stores(tmp_path)
    at_commit, go_on = asyncio.Event(), asyncio.Event()

    async def broken_commit():
        at_commit.set()
        await go_on.wait()
        raise sqlite3.OperationalError("disk I/O error")

    commit, grants._db.commit = grants._db.commit, broken_commit
    try:
        delivery = asyncio.create_task(grants.deliver_set_once("ctl", "set", ("a2a_receive",)))
        await asyncio.wait_for(at_commit.wait(), 5)
        args = ("ctl",) if reader == "list_grants" else ()
        read = asyncio.create_task(getattr(grants, reader)(*args))
        await asyncio.wait({read}, timeout=0.5)
        go_on.set()
        with pytest.raises(sqlite3.OperationalError):
            await delivery
        assert await asyncio.wait_for(read, 5) == []
    finally:
        grants._db.commit = commit
        await _close(registry, grants)

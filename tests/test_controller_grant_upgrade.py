"""tsk-oxo3uu: delivering the controller's grant set when something fails."""
from __future__ import annotations

import time

import pytest

import tinyagentos.controller_grant_upgrade as upgrade
import tinyagentos.controller_service_identity as csi
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.controller_service_identity import controller_token_path

from test_service_identity_controller_bus_grant import (
    _close,
    _seed_old_install,
    _stores,
)

BOTH = {"records:write", "a2a_receive"}


async def _pass(data_dir, broken_grant=None):
    """One start-up or hourly pass; returns (scopes held after it, status)."""
    registry, grants, _d, keypair = await _stores(data_dir)
    if broken_grant is not None:
        async def add_grant(*_args, **_kwargs):
            raise broken_grant

        grants.add_grant = add_grant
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


@pytest.mark.asyncio
class TestDeliveryUnderFailure:
    async def test_a_new_identity_does_not_depend_on_an_old_marker(self, tmp_path):
        upgrade.marker_path(tmp_path).write_bytes(b"\xff\xfe")
        scopes, status = await _pass(tmp_path)
        assert scopes == BOTH
        assert status["status"] == "ok"
        assert (await _pass(tmp_path))[0] == BOTH

    async def test_a_write_that_fails_after_the_marker_is_in_place(
        self, tmp_path, monkeypatch
    ):
        # The marker stays and later passes believe it, so the grant must stay.
        await _seed_old_install(tmp_path)
        real = upgrade.atomic_write_bytes

        def late_failure(*args, **kwargs):
            real(*args, **kwargs)
            raise OSError("fsync of the folder")

        monkeypatch.setattr(upgrade, "atomic_write_bytes", late_failure)
        assert (await _pass(tmp_path))[0] == BOTH
        monkeypatch.setattr(upgrade, "atomic_write_bytes", real)
        assert (await _pass(tmp_path))[0] == BOTH

    async def test_a_failed_grant_does_not_stop_the_token_renewal(self, tmp_path):
        _d, keypair, rec = await _seed_old_install(tmp_path)
        old = mint_registry_token(
            rec["canonical_id"], keypair[0], principal_type="service",
            iat=int(time.time()) - csi.TOKEN_TTL_SECONDS + 60,
            exp=int(time.time()) + 60,
        )
        controller_token_path(tmp_path).write_text(old)

        scopes, status = await _pass(tmp_path, broken_grant=RuntimeError("store"))
        assert controller_token_path(tmp_path).read_text() != old
        assert scopes == {"records:write"}
        assert status == {"status": "error", "reason": "grants_incomplete"}

        scopes, status = await _pass(tmp_path)
        assert scopes == BOTH
        assert status["status"] == "ok"

    async def test_a_new_identity_whose_grants_fail_gets_the_full_set_later(
        self, tmp_path
    ):
        with pytest.raises(RuntimeError):
            await _pass(tmp_path, broken_grant=RuntimeError("store"))
        assert not controller_token_path(tmp_path).exists()
        assert (await _pass(tmp_path))[0] == BOTH

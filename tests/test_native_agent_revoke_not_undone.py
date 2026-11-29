"""The hourly OS-agent token loop must never undo a revoke."""
from __future__ import annotations

import time

import pytest

from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.native_agent_identity import (
    NATIVE_AGENT_ORIGIN,
    ensure_native_agent_identity,
    token_path,
)
from tests.test_native_agent_identity import _ensure, _stores


async def _native_rows(registry, data_dir):
    install = (data_dir / ".install_id").read_text().strip()
    rows = await registry.list_for_install(install)
    return [r for r in rows if r.get("origin") == NATIVE_AGENT_ORIGIN]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["revoked", "suspended"])
async def test_a_revoked_or_suspended_os_agent_is_not_replaced_or_rewritten(tmp_path, status):
    stores = await _stores(tmp_path)
    registry, _grants, data_dir, _keys = stores
    rec = await _ensure(stores)
    assert rec is not None
    before = token_path(data_dir).read_bytes()
    if status == "revoked":
        await registry.revoke(rec["canonical_id"])
    else:
        await registry.set_status(rec["canonical_id"], "suspended")

    await _ensure(stores)  # what one pass of the hourly loop does

    rows = await _native_rows(registry, data_dir)
    assert [r["canonical_id"] for r in rows] == [rec["canonical_id"]], "a new identity was minted"
    assert rows[0]["status"] == status
    assert token_path(data_dir).read_bytes() == before, "the token file was rewritten"


@pytest.mark.asyncio
async def test_a_token_for_another_identity_is_not_overwritten(tmp_path):
    stores = await _stores(tmp_path)
    _registry, _grants, data_dir, keys = stores
    rec = await _ensure(stores)
    other = mint_registry_token("someone-else", keys[0], iat=int(time.time()) - 10**7)
    token_path(data_dir).write_text(other)

    await _ensure(stores)

    assert token_path(data_dir).read_text() == other, "renewed a token that is not this install's agent"
    assert rec is not None

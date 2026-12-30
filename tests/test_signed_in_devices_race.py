"""Two sign-ins of one device at the same moment, then its removal."""
from __future__ import annotations

import asyncio

import pytest

from helpers.device_link_harness import admin_client
from test_signed_in_devices import _issue, _signed_in, pi  # noqa: F401


@pytest.mark.asyncio
async def test_no_session_of_two_sign_ins_at_once_survives_the_removal(pi, monkeypatch):  # noqa: F811
    key, did = await _signed_in(pi, "phone")
    sso, auth = pi.app.state.sso, pi.app.state.auth
    read = sso.live_tokens

    async def slow_read(**kw):
        found = await read(**kw)
        await asyncio.sleep(0.05)  # the other sign-in reads in this gap
        return found

    monkeypatch.setattr(sso, "live_tokens", slow_read)
    answers = await asyncio.gather(_issue(pi, key, "phone"), _issue(pi, key, "phone"))
    assert [a.status_code for a in answers] == [200, 200]
    tokens = [a.json()["session"] for a in answers]
    assert sum(auth.session_exists(t) for t in tokens) == 1

    async with admin_client(pi) as c:
        assert (await c.delete(f"/api/settings/signed-in-devices/{did}")).status_code == 200
    assert not any(auth.session_exists(t) for t in tokens)

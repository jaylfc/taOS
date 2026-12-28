"""The collector's installer asks, waits for the owner and keeps the credential."""
from __future__ import annotations

import pytest

from .conftest import TLS
from .test_live_requests import _answer


@pytest.mark.asyncio
@pytest.mark.parametrize("value,code", [("approve", 0), ("deny", 1)])
async def test_the_installer_asks_waits_and_keeps_the_credential(live, tmp_path, value, code):
    from tinyagentos.session_collector.ask import ask
    from tinyagentos.session_collector.credential import read_credential

    path = tmp_path / "collector-credential"
    answered = []

    async def owner_answers(_seconds):
        items = (await live.admin.get("/api/decisions")).json()["items"]
        card = next(d for d in items if d["status"] == "pending")
        answered.append((await _answer(live.admin, card, value)).status_code)

    async with live.anon(TLS) as machine:
        got = await ask(machine, TLS, "workbench", path, sleep=owner_answers)
    assert (got, answered) == (code, [200])
    assert path.exists() == (value == "approve")
    if value == "approve":
        credential, fingerprint, port = read_credential(path)
        assert credential.startswith("taoscol_") and fingerprint and port
        assert path.stat().st_mode & 0o777 == 0o600

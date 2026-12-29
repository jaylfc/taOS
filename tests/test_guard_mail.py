# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Mail is for people: an agent token reaches none of the mail routes."""
from __future__ import annotations

import pytest

from guard_support import _anon, _clients, ownerless_token, w  # noqa: F401
from tinyagentos import mail_client
from tinyagentos.mail_store import MailAccountStore

pytestmark = pytest.mark.asyncio

ACCOUNT = {"email_address": "a@mail.example", "imap_host": "imap.example",
           "smtp_host": "smtp.example", "username": "a", "password": "made-up"}


async def _ready(w, monkeypatch, tmp_path):
    app = w["app"]
    app.state.mail_store = MailAccountStore(tmp_path / "guard-mail.db")
    await app.state.mail_store.init()
    used = []

    def fake(result):
        async def run(*args, **kwargs):
            used.append(result)
            return result
        return run

    monkeypatch.setattr(mail_client, "list_folders", fake([]))
    monkeypatch.setattr(mail_client, "list_messages", fake([]))
    monkeypatch.setattr(mail_client, "get_message", fake(None))
    monkeypatch.setattr(mail_client, "send_message", fake(None))
    return app, _clients(w), used


def _calls(account_id):
    base = f"/api/mail/accounts/{account_id}"
    return [("get", "/api/mail/accounts", None), ("post", "/api/mail/accounts", ACCOUNT),
            ("get", f"{base}/folders", None), ("get", f"{base}/messages", None),
            ("get", f"{base}/messages/1", None), ("post", f"{base}/send", {"to": "x@mail.example"}),
            ("delete", base, None)]


async def _call(client, method, url, body):
    return await (getattr(client, method)(url, json=body) if body else getattr(client, method)(url))


async def test_an_agent_token_reaches_no_mail_route(w, monkeypatch, tmp_path):
    app, c, used = await _ready(w, monkeypatch, tmp_path)
    r = await c["alice"].post("/api/mail/accounts", json=ACCOUNT)
    assert r.status_code == 201, r.text
    account_id = r.json()["id"]
    for method, url, body in _calls(account_id):
        r = await _call(c["alice_tok"], method, url, body)
        assert r.status_code == 403, f"{method} {url}: {r.status_code} {r.text}"
        assert (await _call(ownerless_token(app), method, url, body)).status_code in (401, 403)
        assert (await _call(_anon(app), method, url, body)).status_code == 401
    assert used == []
    assert [a["id"] for a in await app.state.mail_store.list_for_user(w["alice"])] == [account_id]


@pytest.mark.parametrize("who", ["alice", "admin", "host"])
async def test_a_person_still_uses_their_mail(w, monkeypatch, tmp_path, who):
    _, c, used = await _ready(w, monkeypatch, tmp_path)
    r = await c[who].post("/api/mail/accounts", json=ACCOUNT)
    assert r.status_code == 201, r.text
    for method, url, body in _calls(r.json()["id"]):
        r = await _call(c[who], method, url, body)
        assert r.status_code in (200, 201, 404), f"{method} {url}: {r.status_code} {r.text}"
    assert len(used) == 4


async def test_every_mail_route_uses_the_one_dependency(w):
    from tinyagentos.auth_context import current_user
    from tinyagentos.person_guards import person_user
    from tinyagentos.routes.mail import router

    routes = [r for r in router.routes if r.path.startswith("/api/mail")]
    assert len(routes) == 7
    for route in routes:
        calls = {d.call for d in route.dependant.dependencies}
        assert person_user in calls and current_user not in calls, route.path

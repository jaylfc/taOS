"""Tests for the taosctl lists command group (tsk-2g3oow).

The four verbs mirror the four MCP tools: show, add, change, order. Identity
is the signed-in agent's own; no verb takes an --agent argument (care item 1:
no argument names another agent).

RED first: the ``lists`` noun does not exist yet.
"""
from __future__ import annotations

import pytest

from tinyagentos.cli.taosctl import __main__ as cli_main
from tinyagentos.routes.agent_list_support import ReorderIn


class _FakeClient:
    def __init__(self, *a, **k):
        self.calls = []
        self.base_url = "http://x"
        self.token = "t"

    def get(self, path, params=None):
        self.calls.append(("GET", path, params))
        return {"items": []}

    def post(self, path, body=None, params=None):
        self.calls.append(("POST", path, body))
        return {"id": "x"}

    def patch(self, path, body=None):
        self.calls.append(("PATCH", path, body))
        return {"id": "x"}

    def put(self, path, body=None):
        self.calls.append(("PUT", path, body))
        return {"items": []}

    def request(self, method, path, body=None, params=None):
        self.calls.append((method, path, body))
        return {"status": "ok"}


def _run(monkeypatch, argv, fake):
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    return cli_main.main(argv)


def test_lists_show_hits_the_signed_in_agents_list(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["lists", "show", "--agent", "me"], fake)
    assert rc == 0
    method, path, params = fake.calls[0]
    assert method == "GET" and path == "/api/agents/me/list"


def test_lists_show_passes_state_filter(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["lists", "show", "--agent", "me", "--state", "open"], fake)
    assert rc == 0
    method, path, params = fake.calls[0]
    assert method == "GET" and path == "/api/agents/me/list"
    assert params and params.get("state") == "open"


def test_lists_add_posts_text_and_asked(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["lists", "add", "--agent", "me", "--text", "do it",
                            "--asked", "should I?"], fake)
    assert rc == 0
    method, path, body = fake.calls[0]
    assert method == "POST" and path == "/api/agents/me/list/items"
    assert body["text"] == "do it" and body["asked"] == "should I?"


def test_lists_change_patches_with_base_version(monkeypatch):
    fake = _FakeClient()
    rc = _run(monkeypatch, ["lists", "change", "--agent", "me", "--item", "i1",
                            "--state", "done", "--proof", "tested", "--base-version", "3"], fake)
    assert rc == 0
    method, path, body = fake.calls[0]
    assert method == "PATCH" and path == "/api/agents/me/list/items/i1"
    assert body["state"] == "done" and body["proof"] == "tested"
    assert body["base_version"] == 3


def test_lists_order_puts_the_items_in_order(monkeypatch):
    class _WithItems(_FakeClient):
        def get(self, path, params=None):
            self.calls.append(("GET", path, params))
            return {"items": [{"id": "a", "version": 4}, {"id": "b", "version": 7}]}

    fake = _WithItems()
    rc = _run(monkeypatch, ["lists", "order", "--agent", "me", "--item", "a:1", "--item", "b:2"], fake)
    assert rc == 0
    method, path, body = fake.calls[-1]
    assert method == "PUT" and path == "/api/agents/me/list/items/reorder"
    # The route refuses a payload its own model does not accept.
    parsed = ReorderIn.model_validate(body)
    assert [(e.id, e.position, e.base_version) for e in parsed.items] == [("a", 1, 4), ("b", 2, 7)]


def test_lists_order_refuses_an_item_that_is_not_on_the_list(monkeypatch):
    fake = _FakeClient()
    with pytest.raises(SystemExit):
        _run(monkeypatch, ["lists", "order", "--agent", "me", "--item", "gone:1"], fake)
    assert [c[0] for c in fake.calls] == ["GET"]


def test_lists_change_needs_base_version(monkeypatch):
    # done needs proof and a base version; missing them must error, not POST.
    fake = _FakeClient()
    with pytest.raises(SystemExit):
        _run(monkeypatch, ["lists", "change", "--agent", "me", "--item", "i1",
                           "--state", "done", "--proof", "x"], fake)
    assert fake.calls == []

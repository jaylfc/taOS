"""Tests for text_repair module."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request
from test_routes_a2a_bus import _mock_bus_client
from test_routes_a2a_gpu_lease import FakeBus, _install_fake_bus

from tinyagentos.text_repair import clean_text, clean_json

pytestmark = pytest.mark.asyncio


class TestCleanText:
    async def test_plain_text_unchanged(self):
        result = clean_text("hello world")
        assert result == "hello world"

    async def test_emoji_unchanged(self):
        result = clean_text("\U0001f600")
        assert result == "\U0001f600"

    async def test_damaged_surrogate_ce2(self):
        # "\udce2" is a lone surrogate that cannot be encoded as UTF-8 directly.
        # surrogateescape should recover it as three bytes, and "replace" gives U+FFFD.
        result = clean_text("Save\udce2")
        assert result == "Save\ufffd"

    async def test_damaged_surrogate_sequence(self):
        # three escaped bytes are one whole character
        result = clean_text("a\udce2\udc80\udc94b")
        assert result == "a\u2014b"

    async def test_surrogate_range_d800_dfff(self):
        result = clean_text("x\ud800y")
        assert result == "x\ufffdy"

    async def test_a_whole_character_survives_other_damage(self):
        assert clean_text("a\udce2\udc80\udc94b\ud800") == "a\u2014b\ufffd"
        assert clean_text("\udfff\udce2\udc80\udc94\udc7f\udce2") == "\ufffd\u2014\ufffd\ufffd"


class TestCleanJson:
    async def test_nested_dict_list(self):
        input_ = {"a": 1, "b": [2, 3], "c": {"d": 4}}
        result = clean_json(input_)
        assert result == {"a": 1, "b": [2, 3], "c": {"d": 4}}

    async def test_damaged_key(self):
        # A dict with a damaged key should still work; keys are cleaned too.
        input_ = {"\udce2": "value"}
        result = clean_json(input_)
        assert result == {"\ufffd": "value"}

    async def test_numbers_unchanged(self):
        input_ = {"a": 42, "b": 3.14}
        result = clean_json(input_)
        assert result == {"a": 42, "b": 3.14}

    async def test_none_and_true_unchanged(self):
        input_ = {"a": None, "b": True}
        result = clean_json(input_)
        assert result == {"a": None, "b": True}

    async def test_input_not_mutated(self):
        input_ = {"a": 1, "b": "\udce2"}
        original = input_.copy()
        clean_json(input_)
        assert input_ == original

    async def test_deep_nesting(self):
        input_ = {
            "level1": {
                "level2": {
                    "level3": "\udce2",
                    "normal": "hello",
                },
                "list": ["a\udce2b", 1],
            }
        }
        result = clean_json(input_)
        assert result["level1"]["level2"]["level3"] == "\ufffd"
        assert result["level1"]["level2"]["normal"] == "hello"
        assert result["level1"]["list"][0] == "a\ufffdb"
        assert result["level1"]["list"][1] == 1


class TestRoutesWithDamagedMessages:
    async def test_bus_messages_with_damaged_middle(self, client):
        """GET /api/a2a/bus/messages?channel=build with three messages, the
        middle one damaged: 200, three messages, the other two word for word
        the same."""
        payload = {
            "messages": [
                {"id": "m1", "ts": 1000, "from": "a", "body": "hello"},
                {"id": "m2", "ts": 2000, "from": "b", "body": "Save\udce2"},
                {"id": "m3", "ts": 3000, "from": "c", "body": "world"},
            ],
        }
        with patch(
            "tinyagentos.routes.a2a_bus.httpx.AsyncClient",
            return_value=_mock_bus_client(payload),
        ):
            resp = await client.get(
                "/api/a2a/bus/messages",
                params={"channel": "build"},
            )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["messages"]) == 3
        # The damaged message should be repaired
        assert data["messages"][1]["body"] == "Save\ufffd"
        # The other two should be unchanged
        assert data["messages"][0]["body"] == "hello"
        assert data["messages"][2]["body"] == "world"

    async def test_bus_channels_with_damaged_name(self, client):
        """GET /api/a2a/bus/channels with a damaged channel name."""
        payload = {
            "channels": [
                {"channel": "build", "members": [], "message_count": 0, "created_ts": 100, "last_ts": 2000},
                {"channel": "Save\udce2", "members": [], "message_count": 0, "created_ts": 500, "last_ts": 3000},
                {"channel": "dev", "members": [], "message_count": 0, "created_ts": 100, "last_ts": 4000},
            ],
        }
        with patch(
            "tinyagentos.routes.a2a_bus.httpx.AsyncClient",
            return_value=_mock_bus_client(payload),
        ):
            resp = await client.get("/api/a2a/bus/channels")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["channels"]) == 3
        # Channels sorted by last_ts descending: dev (4000), Save\udce2 (3000), build (2000)
        assert data["channels"][0]["channel"] == "dev"
        assert data["channels"][1]["channel"] == "Save\ufffd"
        assert data["channels"][2]["channel"] == "build"

    async def test_proxy_to_bus_damaged_body(self):
        """The unified chat view gets a repaired answer from the bus."""
        import tinyagentos.routes.chat_unified_bus_view as view_mod

        payload = {"messages": [{"id": "m1", "body": "Save\udce2"}, {"id": "m2", "body": "hello"}]}
        with patch("httpx.AsyncClient", return_value=_mock_bus_client(payload)):
            result = await view_mod._proxy_to_bus("GET", "/a2a/messages")
        assert [m["body"] for m in result["messages"]] == ["Save\ufffd", "hello"]
        json.dumps(result, ensure_ascii=False).encode("utf-8")

    async def test_forward_json_damaged_body(self):
        """An inbox answer with a damaged text keeps its status and its other fields."""
        import tinyagentos.routes.a2a_bus_inbox as inbox_mod

        async def receive():
            return {"type": "http.request", "body": b'{"generation": 1}', "more_body": False}

        request = Request(
            {"type": "http", "method": "POST", "path": "/", "headers": [], "query_string": b""},
            receive,
        )
        upstream = MagicMock(status_code=409)
        upstream.json.return_value = {"error": "Save\udce2", "generation": 1}
        ctx = _mock_bus_client({})
        ctx.__aenter__.return_value.post.return_value = upstream
        with (
            patch("tinyagentos.routes.a2a_bus_inbox.httpx.AsyncClient", return_value=ctx),
            patch.object(inbox_mod, "_right_still_holds", AsyncMock(return_value=True)),
        ):
            resp = await inbox_mod._forward_json(request, "/a2a/link/claim", frozenset({"generation"}), "an-agent")
        assert resp.status_code == 409
        assert json.loads(resp.body) == {"error": "Save\ufffd", "generation": 1}


class TestNamesAreComparedAsTheyCame:
    """"room\\ud800" is shown as "room\\ufffd", but it is not the thread "room\\ufffd"."""

    async def test_a_damaged_member_is_not_somebody_else(self):
        from types import SimpleNamespace

        import tinyagentos.routes.chat_unified_bus_view as view_mod

        payload = {"channels": [
            {"id": "theirs", "members": ["me\ud800"]},
            {"id": "mine", "members": ["me\ufffd"], "title": "cut\udce2"},
        ]}
        request = SimpleNamespace(state=SimpleNamespace(user_id="me\ufffd"))
        with (
            patch.object(view_mod, "_bus_read_credential", AsyncMock(return_value=None)),
            patch("httpx.AsyncClient", return_value=_mock_bus_client(payload)),
        ):
            answer = await view_mod.list_channels_view(request)
        assert [(c["id"], c.get("title")) for c in answer["channels"]] == [("mine", "cut\ufffd")]

    async def test_the_activity_feed_shows_repaired_names_and_compares_raw_ones(self):
        from tinyagentos.activity.feed import A2A, MESSAGE, ActivityFeed
        from tinyagentos.activity.view import People, shown

        feed = ActivityFeed()
        feed.record(MESSAGE, "ann", A2A, members=["ann", "bob"], about="room\ud800")
        feed.record(MESSAGE, "ann", A2A, members=["ann", "bob", "me\ud800"], about="room\ufffd")
        who = People("me\ufffd")
        who.who.update(ann="1", bob="2")
        who.names.update({"1": "ann", "2": "bob"})
        shown = [shown(p, who, "me\ufffd", set()) for p in feed.pulses()]
        assert [s["about"] for s in shown[0] if "about" in s] == ["room\ufffd"]
        assert shown[1] == []  # "me\\ud800" is nobody we know, so the thread is closed

    async def test_a_damaged_node_name_never_releases_another_node(self, client, app, monkeypatch):
        bus = FakeBus()
        _install_fake_bus(monkeypatch, bus)
        bus.seed("[GPU CLAIM] node=box\ufffd holder=@peer vram=9gb", sender="@peer")
        bus.seed("[GPU RELEASE] node=box\ud800 holder=@peer", sender="@peer")
        resp = await client.get("/api/a2a/gpu/check", params={"node": "box\ufffd", "vram_mb": 2048})
        assert resp.status_code == 200, resp.text
        assert [c["node"] for c in resp.json()["claims"]] == ["box\ufffd"]

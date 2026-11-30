import asyncio
import time
from unittest.mock import patch

import pytest

from tinyagentos.config import AppConfig, load_config, save_config
from tinyagentos.model_routing import (
    DEFAULT,
    HOME,
    HOME_ROUTE,
    LOCAL,
    PHONE,
    SPLIT,
    QUEUED_MESSAGE,
    ROUTING_TABLE,
    LONG_CONTEXT_TOKENS,
    ModelRoutingError,
    RouteDecision,
    coerce_routing,
    count_tokens,
    decide,
    enqueue,
    is_home_reachable,
    list_queued,
    pop_queued,
    request_class,
    route_for_class,
    classify_request,
    clear_queued,
)


class TestModelRoutingValues:
    def test_three_values(self):
        assert SPLIT == "split"
        assert HOME == "home"
        assert PHONE == "phone"
        assert DEFAULT == SPLIT

    def test_coerce_accepts_and_rejects(self):
        assert coerce_routing("split") == "split"
        assert coerce_routing("home") == "home"
        assert coerce_routing("phone") == "phone"
        with pytest.raises(ModelRoutingError):
            coerce_routing("bogus")
        with pytest.raises(ModelRoutingError):
            coerce_routing("")


class TestClassifierTable:
    def test_table_routes_each_class_per_setting(self):
        """Every cell of ROUTING_TABLE routes as declared in the spec."""
        for cls, rows in ROUTING_TABLE.items():
            for setting, expected in rows.items():
                assert route_for_class(cls, setting) == expected

    def test_route_for_class_unknown_class_raises(self):
        with pytest.raises(KeyError):
            route_for_class("no_such_class")


class TestClassifierSplit:
    def test_split_run_check_local(self):
        for tool in ("run_command", "check_command"):
            assert classify_request(tool=tool, setting=SPLIT) == LOCAL
            assert route_for_class("run_check", SPLIT) == LOCAL

    def test_split_read_local(self):
        assert classify_request(tool="read_file", setting=SPLIT) == LOCAL

    def test_split_look_up_local(self):
        for tool in ("list_directory", "grep_file", "get_state", "check_state", "look_up"):
            assert classify_request(tool=tool, setting=SPLIT) == LOCAL

    def test_split_edit_home(self):
        for tool in ("edit_file", "write_file", "delete_file"):
            assert classify_request(tool=tool, setting=SPLIT) == HOME_ROUTE

    def test_split_state_change_home(self):
        for tool in ("update_state", "create_list", "append_list"):
            assert classify_request(tool=tool, setting=SPLIT) == HOME_ROUTE

    def test_split_multi_step_home(self):
        assert classify_request(tool="read_file", setting=SPLIT, is_multi_step=True) == HOME_ROUTE
        assert request_class(tool="read_file", is_multi_step=True) == "multi_step"

    def test_split_long_context_home(self):
        prompt = "word " * (LONG_CONTEXT_TOKENS + 1)
        assert count_tokens(prompt) > LONG_CONTEXT_TOKENS
        assert classify_request(prompt, tool="read_file", setting=SPLIT) == HOME_ROUTE
        assert request_class(prompt=prompt) == "long_context"

    def test_split_long_context_just_under_stays_local(self):
        prompt = "word " * LONG_CONTEXT_TOKENS
        assert count_tokens(prompt) == LONG_CONTEXT_TOKENS
        assert classify_request(prompt, tool="read_file", setting=SPLIT) == LOCAL

    def test_split_long_context_wins_over_read(self):
        prompt = "word " * (LONG_CONTEXT_TOKENS + 1)
        assert classify_request(prompt, tool="read_file", setting=SPLIT) == HOME_ROUTE

    def test_split_unknown_tool_stays_local(self):
        assert classify_request(tool="mystery_tool", setting=SPLIT) == LOCAL
        assert classify_request(setting=SPLIT) == LOCAL


class TestClassifierHomeAndPhone:
    def test_home_everything_home(self):
        assert classify_request(tool="read_file", setting=HOME) == HOME_ROUTE
        assert classify_request(tool="edit_file", setting=HOME) == HOME_ROUTE
        assert classify_request(setting=HOME) == HOME_ROUTE

    def test_phone_everything_local(self):
        assert classify_request(tool="edit_file", setting=PHONE) == LOCAL
        assert classify_request(tool="read_file", setting=PHONE) == LOCAL
        assert classify_request(setting=PHONE) == LOCAL


class TestDefault:
    def test_default_is_split(self):
        assert AppConfig().model_routing == SPLIT


class TestPersistence:
    def test_model_routing_round_trips_through_config_file(self, tmp_path):
        path = tmp_path / "config.yaml"
        cfg = AppConfig(config_path=path, model_routing=HOME)
        save_config(cfg, path)
        loaded = load_config(path)
        assert loaded.model_routing == HOME

    def test_model_routing_default_not_written(self, tmp_path):
        path = tmp_path / "config.yaml"
        cfg = AppConfig(config_path=path)
        save_config(cfg, path)
        assert "model_routing" not in path.read_text()
        assert load_config(path).model_routing == SPLIT

    def test_model_routing_invalid_in_config_falls_back_to_default(self, tmp_path):
        path = tmp_path / "config.yaml"
        path.write_text("model_routing: not-a-real-value\n")
        assert load_config(path).model_routing == SPLIT


class TestQueue:
    def test_enqueue_list_pop_round_trip(self, tmp_path):
        req = enqueue(tmp_path, "edit the file", "edit_file", SPLIT, HOME_ROUTE)
        assert req.route == HOME_ROUTE
        pending = list_queued(tmp_path)
        assert len(pending) == 1
        assert pending[0].id == req.id
        assert pending[0].prompt == "edit the file"
        popped = pop_queued(tmp_path)
        assert popped.id == req.id
        assert list_queued(tmp_path) == []

    def test_pop_empty_queue_returns_none(self, tmp_path):
        assert pop_queued(tmp_path) is None
        assert clear_queued(tmp_path) == 0

    def test_clear_queued(self, tmp_path):
        enqueue(tmp_path, "a", None, SPLIT, HOME_ROUTE)
        enqueue(tmp_path, "b", None, SPLIT, HOME_ROUTE)
        assert clear_queued(tmp_path) == 2
        assert list_queued(tmp_path) == []


class TestDecide:
    @pytest.mark.asyncio
    async def test_decide_split_edit_queues_when_home_unreachable(self, tmp_path):
        cfg = AppConfig(config_path=tmp_path / "config.yaml", model_routing=SPLIT, memory_url="http://home.example:7900")
        decision = await decide("edit the config", "edit_file", cfg, reachable=False)
        assert isinstance(decision, RouteDecision)
        assert decision.route == HOME_ROUTE
        assert decision.queued is True
        assert decision.message == QUEUED_MESSAGE
        assert len(list_queued(tmp_path)) == 1

    @pytest.mark.asyncio
    async def test_decide_split_edit_runs_when_home_reachable(self, tmp_path):
        cfg = AppConfig(config_path=tmp_path / "config.yaml", model_routing=SPLIT)
        decision = await decide("edit the config", "edit_file", cfg, reachable=True)
        assert decision.route == HOME_ROUTE
        assert decision.queued is False
        assert decision.message is None
        assert list_queued(tmp_path) == []

    @pytest.mark.asyncio
    async def test_decide_split_read_stays_local(self, tmp_path):
        cfg = AppConfig(config_path=tmp_path / "config.yaml", model_routing=SPLIT)
        decision = await decide("read a file", "read_file", cfg, reachable=False)
        assert decision.route == LOCAL
        assert decision.queued is False
        assert list_queued(tmp_path) == []

    @pytest.mark.asyncio
    async def test_decide_phone_stays_local(self, tmp_path):
        cfg = AppConfig(config_path=tmp_path / "config.yaml", model_routing=PHONE)
        decision = await decide("edit the config", "edit_file", cfg, reachable=True)
        assert decision.route == LOCAL
        assert decision.queued is False

    @pytest.mark.asyncio
    async def test_decide_home_queues_when_unreachable(self, tmp_path):
        cfg = AppConfig(config_path=tmp_path / "config.yaml", model_routing=HOME)
        decision = await decide("read a file", "read_file", cfg, reachable=False)
        assert decision.route == HOME_ROUTE
        assert decision.queued is True
        assert decision.message == QUEUED_MESSAGE

    @pytest.mark.asyncio
    async def test_is_home_reachable_false_for_empty_url(self):
        assert await is_home_reachable("") is False


class TestRoutes:
    @pytest.mark.asyncio
    async def test_get_model_routing_default_split(self, client):
        resp = await client.get("/api/settings/model-routing")
        assert resp.status_code == 200
        assert resp.json()["routing"] == SPLIT

    @pytest.mark.asyncio
    async def test_put_model_routing_persists(self, client):
        resp = await client.put("/api/settings/model-routing", json={"routing": "home"})
        assert resp.status_code == 200
        assert resp.json()["routing"] == "home"
        resp = await client.get("/api/settings/model-routing")
        assert resp.json()["routing"] == "home"

    @pytest.mark.asyncio
    async def test_put_model_routing_rejects_invalid(self, client):
        resp = await client.put("/api/settings/model-routing", json={"routing": "bogus"})
        assert resp.status_code == 400
        assert "model_routing" in resp.json()["error"]

    @pytest.mark.asyncio
    async def test_agent_request_without_confirm_is_refused(self, client):
        resp = await client.post("/api/settings/model-routing/agent-request", json={"routing": "home"})
        assert resp.status_code == 400, resp.text
        assert "confirm" in resp.json()["error"].lower() or "consent" in resp.json()["error"].lower()
        # The setting must not have changed.
        resp = await client.get("/api/settings/model-routing")
        assert resp.json()["routing"] == SPLIT

    @pytest.mark.asyncio
    async def test_agent_request_with_confirm_succeeds(self, client):
        resp = await client.post(
            "/api/settings/model-routing/agent-request",
            json={"routing": "phone", "confirm": True},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["routing"] == "phone"
        resp = await client.get("/api/settings/model-routing")
        assert resp.json()["routing"] == "phone"

    @pytest.mark.asyncio
    async def test_agent_request_rejects_invalid_routing(self, client):
        resp = await client.post(
            "/api/settings/model-routing/agent-request",
            json={"routing": "bogus", "confirm": True},
        )
        assert resp.status_code == 400

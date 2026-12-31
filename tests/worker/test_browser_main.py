"""Smoke tests for tinyagentos.worker.browser_main.build()."""
from __future__ import annotations

import asyncio

import pytest

from tinyagentos.worker.browser_main import TOKEN_ENV, build, serve, server_config


class TestBrowserMainBuild:
    def test_build_returns_app_and_agent(self):
        app, agent = build("http://controller:6969", node_ip="10.0.0.5")
        assert app is not None
        assert agent is not None

    def test_app_has_start_route(self):
        app, _ = build("http://controller:6969", node_ip="10.0.0.5")
        paths = [route.path for route in app.routes]
        assert "/worker/browser/start" in paths

    def test_app_has_stop_route(self):
        app, _ = build("http://controller:6969", node_ip="10.0.0.5")
        paths = [route.path for route in app.routes]
        assert "/worker/browser/stop" in paths

    def test_agent_has_browser_capability(self):
        _, agent = build("http://controller:6969", node_ip="10.0.0.5")
        assert "browser" in agent.extra_capabilities

    def test_agent_advertise_url_uses_node_ip_and_port(self):
        _, agent = build("http://controller:6969", node_ip="10.0.0.5", http_api_port=7080)
        assert agent.advertise_url == "http://10.0.0.5:7080"

    def test_agent_advertise_url_custom_port(self):
        _, agent = build("http://controller:6969", node_ip="node.example", http_api_port=9090)
        assert agent.advertise_url == "http://node.example:9090"

    def test_agent_name_forwarded(self):
        _, agent = build("http://controller:6969", node_ip="10.0.0.5", name="my-browser-node")
        assert agent.name == "my-browser-node"


class TestWhoReachesTheServer:
    """Whoever reaches this server starts containers (found while hardening the workers)."""

    def _config(self, node_ip: str, token: str | None):
        app, _ = build("http://controller:6969", node_ip=node_ip, auth_token=token)
        return server_config(app, node_ip=node_ip, http_api_port=7080, auth_token=token)

    @pytest.mark.parametrize("node_ip", ["192.0.2.7", "node.example", "::", "0.0.0.0"])
    def test_no_start_on_the_network_without_a_secret(self, node_ip):
        with pytest.raises(SystemExit, match=TOKEN_ENV):
            self._config(node_ip, None)
        with pytest.raises(SystemExit, match=TOKEN_ENV):
            self._config(node_ip, "")

    def test_listens_only_where_the_controller_calls(self):
        assert self._config("192.0.2.7", "s3cret").host == "192.0.2.7"

    @pytest.mark.parametrize("node_ip", ["127.0.0.1", "::1", "localhost"])
    def test_this_machine_alone_needs_none(self, node_ip):
        assert self._config(node_ip, None).host == node_ip

    def test_serve_uses_that_configuration(self, monkeypatch):
        """The real start, not only the helper: refused before anything listens."""
        monkeypatch.setattr("uvicorn.Server.serve", lambda self: pytest.fail("started"))
        with pytest.raises(SystemExit, match=TOKEN_ENV):
            asyncio.run(serve("http://controller:6969", node_ip="192.0.2.7"))


@pytest.mark.asyncio
async def test_controller_and_server_share_the_secret(monkeypatch, tmp_path):
    """The controller reads the same variable and sends it."""
    from tinyagentos.app import create_app

    monkeypatch.setenv(TOKEN_ENV, "s3cret")
    app = create_app(data_dir=tmp_path)
    async with app.router.lifespan_context(app):
        assert app.state.browser_worker_auth_token == "s3cret"

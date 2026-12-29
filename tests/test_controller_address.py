"""Where this machine reaches its own controller. Requests to it carry the admin
token, so they may only go to an address the controller itself listens on."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tinyagentos import reset_cli
from tinyagentos.auth import AuthManager
from tinyagentos.controller_address import ConfigUnreadable, controller_endpoint, local_base_url


@pytest.fixture(autouse=True)
def _no_env(monkeypatch):
    for name in ("TAOS_HOST", "TAOS_PORT"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    ("env", "server", "url"),
    [
        ({}, {}, "http://127.0.0.1:6969"),
        ({}, {"host": "0.0.0.0", "port": 5555}, "http://127.0.0.1:5555"),
        ({}, {"host": "::", "port": 5555}, "http://[::1]:5555"),
        ({}, {"host": "192.0.2.5", "port": 5555}, "http://192.0.2.5:5555"),
        ({}, {"host": "2001:db8::5", "port": 5555}, "http://[2001:db8::5]:5555"),
        ({"TAOS_HOST": "127.0.0.2"}, {"host": "0.0.0.0", "port": 5555}, "http://127.0.0.2:5555"),
        ({"TAOS_PORT": "9111"}, {"host": "192.0.2.5", "port": 5555}, "http://127.0.0.1:9111"),
    ],
)
def test_own_requests_go_where_the_controller_listens(monkeypatch, env, server, url):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert local_base_url(server) == url


@pytest.mark.asyncio
async def test_the_taos_agent_uses_the_address_in_use(monkeypatch):
    from tinyagentos import taos_agent_runtime as runtime

    async def no_problem(*_args):
        return None

    monkeypatch.setattr("tinyagentos.llm_gateway.cutover.models_problem", no_problem)
    monkeypatch.setenv("TAOS_HOST", "127.0.0.2")
    monkeypatch.setenv("TAOS_PORT", "9111")
    state = SimpleNamespace(config=SimpleNamespace(server={"port": 5555}))

    assert (await runtime._llm_base_url(state, ["m"])).startswith("http://127.0.0.2:9111/")


@pytest.mark.asyncio
async def test_the_judge_and_the_spans_go_to_the_controller_itself(monkeypatch, tmp_path):
    """Through the real start of the app: both carry this controller's own address."""
    from tinyagentos.app import create_app

    monkeypatch.setenv("TAOS_HOST", "127.0.0.2")
    (tmp_path / "config.yaml").write_text("server:\n  host: 0.0.0.0\n  port: 5555\n")
    seen = {}

    class Judge:
        def __init__(self, litellm_base_url, **_kw):
            seen["judge"] = litellm_base_url

        def __getattr__(self, _name):
            return lambda *a, **k: None

    class Emitter:
        def __init__(self, receiver_url, **_kw):
            seen["emitter"] = receiver_url

        def __getattr__(self, _name):
            return lambda *a, **k: None

    monkeypatch.setattr("tinyagentos.otel.judge.ReasoningJudge", Judge)
    monkeypatch.setattr("tinyagentos.otel.emitter.OTelEmitter", Emitter)
    app = create_app(data_dir=tmp_path)
    async with app.router.lifespan_context(app):
        pass

    assert seen["judge"].startswith("http://127.0.0.2:5555/")
    assert seen["emitter"] == "http://127.0.0.2:5555"


@pytest.mark.parametrize("text", ["", "# only a comment\n", "0\n", "[]\n", "false\n", "server: []\n", "server: 0\n", "server:\n"])
def test_a_config_without_a_usable_content_is_not_a_default(tmp_path, text):
    """An emptied config.yaml says nothing about the port a running controller took."""
    (tmp_path / "config.yaml").write_text(text)
    with pytest.raises(ConfigUnreadable):
        controller_endpoint(tmp_path)


def test_a_config_without_a_server_section_means_the_defaults(tmp_path):
    (tmp_path / "config.yaml").write_text("backends: []\n")
    assert controller_endpoint(tmp_path) == ("0.0.0.0", 6969)


def test_reset_probes_an_ipv6_wildcard_at_its_own_loopback(tmp_path, monkeypatch):
    AuthManager(tmp_path).setup_user("jay", "Jay", "", "hunter2hunter2")
    monkeypatch.setenv("TAOS_HOST", "::")
    seen = []
    monkeypatch.setattr(reset_cli, "controller_is_up", lambda port, host="127.0.0.1": seen.append((host, port)) or True)

    assert reset_cli.reset_cli(["--onboarding", "--yes", "--data-dir", str(tmp_path)]) == 1
    assert seen == [("::1", 6969)]


@pytest.mark.asyncio
async def test_a_saved_host_counts_only_after_a_restart(monkeypatch, tmp_path):
    """PUT /api/config replaces app.state.config; the listener stays where it is until a restart."""
    from tinyagentos import taos_agent_runtime as runtime
    from tinyagentos.app import create_app

    async def no_problem(*_args):
        return None

    monkeypatch.setattr("tinyagentos.llm_gateway.cutover.models_problem", no_problem)
    (tmp_path / "config.yaml").write_text("server:\n  host: 127.0.0.1\n  port: 5555\n")
    app = create_app(data_dir=tmp_path)
    async with app.router.lifespan_context(app):
        app.state.config = SimpleNamespace(server={"host": "127.0.0.2", "port": 7777})
        assert (await runtime._llm_base_url(app.state, ["m"])).startswith("http://127.0.0.1:5555/")

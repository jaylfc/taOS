"""container_provisioning validation and startup resilience for PUT /api/config.

Split out of test_config_put_roundtrip.py (file-size gate): this module covers
the container_provisioning block -- validate_config naming the offending key,
PolicyConfig falling back per bad value so a hand-edited file never stops
startup, and the top-level type checks in app_config_from_mapping that PUT
/api/config turns into 400.
"""

from __future__ import annotations

import copy

import pytest
import yaml

from tinyagentos.config import AppConfig, validate_config

# --- container_provisioning validation and resilience ---

def _put_yaml(container_provisioning: dict, tmp_path=None) -> str:
    """A valid base config with the given container_provisioning block."""
    return yaml.dump({
        "server": {"host": "127.0.0.1", "port": 6971},
        "backends": [{"name": "b", "type": "openai", "url": "http://127.0.0.1:9"}],
        "qmd": {"url": "http://127.0.0.1:7833"},
        "agents": [],
        "metrics": {"poll_interval": 45, "retention_days": 14},
        "container_provisioning": container_provisioning,
    }, sort_keys=False)


@pytest.mark.parametrize("value", ["abc", None, -1, True])
@pytest.mark.asyncio
async def test_put_config_rejects_bad_quota(app, client, tmp_data_dir, value):
    path = tmp_data_dir / "config.yaml"
    before = path.read_bytes()
    running = copy.deepcopy(app.state.config.container_provisioning)
    resp = await client.put(
        "/api/config", json={"yaml": _put_yaml({"quota": value})}
    )
    assert resp.status_code == 400, resp.text
    assert path.read_bytes() == before
    assert app.state.config.container_provisioning == running


@pytest.mark.parametrize("value", ["abc", None, -1, True])
@pytest.mark.asyncio
async def test_put_config_rejects_bad_threshold(app, client, tmp_data_dir, value):
    path = tmp_data_dir / "config.yaml"
    before = path.read_bytes()
    running = copy.deepcopy(app.state.config.container_provisioning)
    resp = await client.put(
        "/api/config", json={"yaml": _put_yaml({"threshold": value})}
    )
    assert resp.status_code == 400, resp.text
    assert path.read_bytes() == before
    assert app.state.config.container_provisioning == running


@pytest.mark.asyncio
async def test_put_config_rejects_bad_per_agent_quota(app, client, tmp_data_dir):
    path = tmp_data_dir / "config.yaml"
    before = path.read_bytes()
    running = copy.deepcopy(app.state.config.container_provisioning)
    resp = await client.put(
        "/api/config",
        json={"yaml": _put_yaml({"per_agent_quota": {"agent1": "abc"}})}
    )
    assert resp.status_code == 400, resp.text
    assert path.read_bytes() == before
    assert app.state.config.container_provisioning == running


@pytest.mark.asyncio
async def test_put_config_rejects_bad_per_agent_threshold(app, client, tmp_data_dir):
    path = tmp_data_dir / "config.yaml"
    before = path.read_bytes()
    resp = await client.put(
        "/api/config",
        json={"yaml": _put_yaml({"per_agent_threshold": {"agent1": -2}})}
    )
    assert resp.status_code == 400, resp.text
    assert path.read_bytes() == before


@pytest.mark.parametrize("block", [
    {"per_agent_quota": None},
    {"per_agent_threshold": None},
])
@pytest.mark.asyncio
async def test_put_config_rejects_null_per_agent(app, client, tmp_data_dir, block):
    path = tmp_data_dir / "config.yaml"
    before = path.read_bytes()
    running = copy.deepcopy(app.state.config.container_provisioning)
    resp = await client.put(
        "/api/config", json={"yaml": _put_yaml(block)}
    )
    assert resp.status_code == 400, resp.text
    assert path.read_bytes() == before
    assert app.state.config.container_provisioning == running


def test_validate_config_names_quota_key():
    config = AppConfig()
    config.container_provisioning = {"quota": "abc"}
    errors = validate_config(config)
    assert any("container_provisioning.quota" in e for e in errors), errors


def test_validate_config_names_threshold_key():
    config = AppConfig()
    config.container_provisioning = {"threshold": None}
    errors = validate_config(config)
    assert any("container_provisioning.threshold" in e for e in errors), errors


def test_validate_config_rejects_bool_quota():
    config = AppConfig()
    config.container_provisioning = {"quota": True}
    errors = validate_config(config)
    assert any("container_provisioning.quota" in e for e in errors), errors


def test_validate_config_rejects_bad_per_agent():
    config = AppConfig()
    config.container_provisioning = {
        "per_agent_quota": {"a": "abc"},
        "per_agent_threshold": {"b": -1},
    }
    errors = validate_config(config)
    assert any("per_agent_quota" in e for e in errors), errors
    assert any("per_agent_threshold" in e for e in errors), errors


def test_validate_config_accepts_good_provisioning():
    config = AppConfig()
    config.container_provisioning = {
        "quota": 0,
        "threshold": 0,
        "per_agent_quota": {"a": 2},
        "per_agent_threshold": {"b": 3},
    }
    assert validate_config(config) == []


def test_policy_config_falls_back_per_bad_value(caplog):
    from tinyagentos.containers.provisioning_policy import PolicyConfig

    cfg = AppConfig()
    cfg.container_provisioning = {"quota": "abc", "threshold": 7}
    with caplog.at_level("WARNING"):
        policy = PolicyConfig.from_app_config(cfg)
    assert policy.quota == 2
    assert policy.threshold == 7
    assert any("container_provisioning.quota" in r.message for r in caplog.records)


def test_policy_config_skips_bad_per_agent_entry(caplog):
    from tinyagentos.containers.provisioning_policy import PolicyConfig

    cfg = AppConfig()
    cfg.container_provisioning = {
        "quota": 3,
        "threshold": 8,
        "per_agent_quota": {"good": 4, "bad": "nope"},
        "per_agent_threshold": {"bad2": None},
    }
    with caplog.at_level("WARNING"):
        policy = PolicyConfig.from_app_config(cfg)
    assert policy.quota == 3
    assert policy.threshold == 8
    assert policy.per_agent_quota == {"good": 4}
    assert policy.per_agent_threshold == {}
    assert any("per_agent_quota" in r.message for r in caplog.records)


def _make_app_with_bad_provisioning(tmp_path, provisioning):
    """create_app with a config.yaml that holds the given bad provisioning block."""
    from tinyagentos.app import create_app

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "config.yaml").write_text(
        yaml.dump({
            "server": {"host": "127.0.0.1", "port": 6971},
            "backends": [{"name": "b", "type": "openai", "url": "http://127.0.0.1:9"}],
            "qmd": {"url": "http://127.0.0.1:7833"},
            "agents": [],
            "metrics": {"poll_interval": 30, "retention_days": 30},
            "container_provisioning": provisioning,
        }, sort_keys=False)
    )
    return create_app(data_dir=data_dir)


@pytest.mark.parametrize("provisioning,quota,threshold,warn_key", [
    ({"quota": "abc", "threshold": 7}, 2, 7, "container_provisioning.quota"),
    ({"quota": None, "threshold": 7}, 2, 7, "container_provisioning.quota"),
    ({"quota": -1, "threshold": 7}, 2, 7, "container_provisioning.quota"),
    ({"quota": True, "threshold": 7}, 2, 7, "container_provisioning.quota"),
    ({"quota": 3, "per_agent_quota": None}, 3, 5, "container_provisioning.per_agent_quota"),
])
def test_create_app_survives_bad_quota(tmp_path, caplog, provisioning, quota, threshold, warn_key):
    import logging

    app = _make_app_with_bad_provisioning(tmp_path, provisioning)
    assert app.state.provisioning_policy.config.quota == quota
    assert app.state.provisioning_policy.config.threshold == threshold
    assert any(
        warn_key in r.getMessage()
        for r in caplog.records
        if r.levelno >= logging.WARNING
    )



@pytest.mark.parametrize("body", [
    {"yaml": yaml.dump({"server": None, "backends": [], "agents": []})},
    {"yaml": yaml.dump({"server": "x", "backends": [], "agents": []})},
    {"yaml": yaml.dump({"server": [1], "backends": [], "agents": []})},
    {"yaml": yaml.dump({"server": {"host": "0.0.0.0", "port": 6969}, "backends": [], "agents": "x"})},
    {"yaml": yaml.dump({"server": {"host": "0.0.0.0", "port": 6969}, "backends": [], "agents": [1]})},
    {"yaml": yaml.dump({"server": {"host": "0.0.0.0", "port": 6969}, "backends": [1], "agents": []})},
    {"yaml": yaml.dump({"server": {"host": "0.0.0.0", "port": 6969}, "backends": "x", "agents": []})},
])
@pytest.mark.asyncio
async def test_put_config_rejects_bad_top_level_types(client, body):
    resp = await client.put("/api/config", json=body)
    assert resp.status_code == 400, resp.text


@pytest.mark.parametrize("body", [
    {"yaml": yaml.dump({"server": None, "backends": [], "agents": []})},
    {"yaml": yaml.dump({"server": {"host": "0.0.0.0", "port": 6969}, "backends": [], "agents": "x"})},
    {"yaml": yaml.dump({"server": {"host": "0.0.0.0", "port": 6969}, "backends": [1], "agents": []})},
])
@pytest.mark.asyncio
async def test_put_config_rejects_bad_top_level_types_validate_only(client, body):
    resp = await client.put("/api/config?validate_only=true", json=body)
    assert resp.status_code == 400, resp.text

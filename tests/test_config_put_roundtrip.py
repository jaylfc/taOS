"""PUT /api/config must keep every AppConfig field a GET just returned.

Saving settings used to rebuild AppConfig from a fixed key list, so a GET
followed by a PUT of the same yaml reset any field that was not on the list.
The sample is built by iterating dataclasses.fields, so a field added to
AppConfig later is written and compared without a new assertion.
"""

from __future__ import annotations

import copy
import dataclasses

import pytest
import yaml

from tinyagentos.config import (
    AppConfig,
    _LITELLM_PORT_LEGACY,
    load_config,
    validate_config,
)
from tinyagentos.config_from_mapping import app_config_from_mapping


def _agent_sample() -> dict:
    """An agent dict normalize_agent will not change, so load stays equal."""
    return {
        "id": "abc123def456",
        "name": "roundtrip-agent",
        "host": "10.1.2.3",
        "qmd_index": "roundtrip",
        "color": "#112233",
        "fallback_models": ["mistral"],
        "on_worker_failure": "pause",
        "paused": True,
        "kv_cache_quant_k": "q8_0",
        "kv_cache_quant_v": "turbo3",
        "kv_cache_quant_boundary_layers": 2,
        "soul_md": "soul text",
        "agent_md": "agent text",
        "memory_plugin": "taosmd",
        "memory_config": {"device_id": "dev-roundtrip", "tier_id": "t1"},
        "memory_mode": "taosmd",
        "source_persona_id": "persona-roundtrip",
        "migrated_to_v2_personas": True,
        "framework_version_tag": "v9",
        "framework_version_sha": "deadbeef",
        "framework_update_status": "idle",
        "framework_update_started_at": None,
        "framework_update_last_error": None,
        "framework_last_snapshot": None,
        "bootstrap_last_seen_at": None,
    }


# Fields whose sample must be valid config, not a generic stand-in.
# validate_config rejects a backend without a url, and to_dict omits device
# and taos_agent while their selector is still "auto".
_SPECIAL = {
    "server": {
        "host": "127.0.0.1",
        "port": 6971,
        "browser_proxy_port": 6972,
        "litellm_port": 7841,
    },
    "backends": [{
        "name": "roundtrip-backend",
        "type": "openai",
        "url": "http://127.0.0.1:9",
        "priority": 3,
    }],
    "qmd": {"url": "http://127.0.0.1:7833"},
    "agents": [_agent_sample()],
    "metrics": {"poll_interval": 45, "retention_days": 14},
    "webhooks": [{"url": "http://127.0.0.1:9/hook", "type": "generic"}],
    "archived_agents": [{"name": "archived-roundtrip", "status": "archived"}],
    "archive": {"target": "path:/var/tmp/taos-roundtrip-archive"},
    "memory_url": "http://127.0.0.1:7901",
    "wake_budget": {
        "global_default": 7,
        "per_agent": {"roundtrip-agent": 4},
        "per_project": {"roundtrip-proj": 3},
    },
    "container_provisioning": {
        "quota": 9,
        "threshold": 11,
        "per_agent_quota": {"roundtrip-agent": 4},
        "per_agent_threshold": {"roundtrip-agent": 8},
        "default_image": "images:debian/trixie",
    },
    "taosmd_dir": "/srv/taosmd-roundtrip",
    "taosmd_restart_cmd": "systemctl restart taosmd-roundtrip",
    "wallhaven_api_key": "roundtrip-wallhaven-key",
    "github_app_id": "123456",
    "lora_ingest_proxy_url": "http://127.0.0.1:3128",
    "device": {"class": "mobile"},
    "taos_agent": {"framework": "picoclaw"},
    "mdns_reflector": {"enabled": True, "interfaces": ["eth0"]},
    "mdns": {"enabled": False},
    "a2a": {"bus_id": "roundtrip-bus"},
    "orb": {"catalog_url": "https://orb.example/catalog"},
}


def _generic_nondefault(default):
    """A value that is not `default`, for a field this file does not special-case."""
    if isinstance(default, dict):
        copied = copy.deepcopy(default)
        copied["roundtrip_marker"] = "set"
        return copied
    if isinstance(default, list):
        return list(default) + ["roundtrip-marker"]
    if isinstance(default, str):
        return f"{default}-roundtrip" if default else "roundtrip"
    if isinstance(default, bool):
        return not default
    if isinstance(default, int):
        return default + 1
    if default is None:
        return "roundtrip"
    return f"roundtrip-{default}"


def _config_sample() -> dict:
    """Non-default value for every AppConfig field except config_path.

    Iterates the dataclass fields so a field added later is included.
    """
    fresh = AppConfig()
    sample = {}
    for f in dataclasses.fields(AppConfig):
        if f.name == "config_path":
            continue
        if f.name in _SPECIAL:
            sample[f.name] = copy.deepcopy(_SPECIAL[f.name])
        else:
            sample[f.name] = _generic_nondefault(getattr(fresh, f.name))
    return sample


def _mismatches(config, written: dict, started_backends: list) -> list[str]:
    """Fields that are not the values written before startup.

    create_app auto-registers catalog backends, so the backends list grows
    before the first request. The PUT must keep that post-start list, and
    the backend we wrote must still be in it unchanged. Every other field
    must equal the value written to the file.
    """
    mismatches = []
    for f in dataclasses.fields(AppConfig):
        if f.name == "config_path":
            continue
        got = getattr(config, f.name)
        if f.name == "backends":
            if got != started_backends:
                mismatches.append(
                    f"backends: post-start list changed ({len(started_backends)} -> {len(got)})"
                )
            want_backend = written["backends"][0]
            if want_backend not in got:
                mismatches.append(f"backends: written backend missing: {want_backend!r}")
            continue
        want = written[f.name]
        if got != want:
            mismatches.append(f"{f.name}: got {got!r} want {want!r}")
    return mismatches


@pytest.fixture
def tmp_data_dir(tmp_path, monkeypatch):
    """Data dir whose config.yaml sets every AppConfig field off its default.

    Overrides the shared fixture so the app starts from this file.
    wallhaven_api_key is env-only and is never part of the yaml GET returns,
    so the same non-default string is also set on WALLHAVEN_API_KEY. A PUT
    that forgets to re-apply the env var resets the field to None.
    """
    sample = _config_sample()
    monkeypatch.setenv("WALLHAVEN_API_KEY", sample["wallhaven_api_key"])
    (tmp_path / "config.yaml").write_text(
        yaml.dump(sample, default_flow_style=False, sort_keys=False)
    )
    (tmp_path / ".setup_complete").touch()
    return tmp_path


@pytest.mark.asyncio
async def test_put_config_roundtrips_every_appconfig_field(client, app, tmp_data_dir):
    written = _config_sample()
    started_backends = copy.deepcopy(app.state.config.backends)

    resp = await client.get("/api/config")
    assert resp.status_code == 200, resp.text
    returned = resp.json()["yaml"]

    put = await client.put("/api/config", json={"yaml": returned})
    assert put.status_code == 200, put.text

    mismatches = _mismatches(app.state.config, written, started_backends)
    assert not mismatches, "PUT /api/config reset fields:\n" + "\n".join(mismatches)

    reloaded = load_config(tmp_data_dir / "config.yaml")
    reloaded_mismatches = _mismatches(reloaded, written, started_backends)
    assert not reloaded_mismatches, (
        "reloaded config.yaml reset fields:\n" + "\n".join(reloaded_mismatches)
    )


def _poke(value) -> None:
    """Mutate a dict or list, and anything nested inside it, in place."""
    if isinstance(value, dict):
        for item in list(value.values()):
            _poke(item)
        value["__alias_probe__"] = 1
    elif isinstance(value, list):
        for item in list(value):
            _poke(item)
        value.append("__alias_probe__")


def test_builder_does_not_alias_or_mutate_caller_mapping():
    """The mapping passed to the shared builder stays intact.

    PUT /api/config parses a mapping and keeps it for the call.
    app_config_from_mapping then migrates server, agents and backends in
    place, and later routes edit the stored dicts (wake_budget.per_agent,
    metrics, agents). Those edits must not change the caller's object.
    Every dict or list field is checked, so a field added later is too.
    """
    data = _config_sample()
    snapshot = copy.deepcopy(data)
    cfg, pin = app_config_from_mapping(
        data,
        wallhaven_api_key=data["wallhaven_api_key"],
    )
    assert pin is False
    assert data == snapshot

    for f in dataclasses.fields(AppConfig):
        if f.name not in data:
            continue
        raw = data[f.name]
        if not isinstance(raw, (dict, list)):
            continue
        got = getattr(cfg, f.name)
        assert got is not raw, f.name
        _poke(got)
    assert cfg.wake_budget["per_agent"] is not data["wake_budget"]["per_agent"]
    assert data == snapshot

    legacy = {
        "server": {"host": "127.0.0.1", "port": 1},
        "agents": [{"name": "bare"}],
        "backends": [{
            "name": "local-npu",
            "type": "rkllama",
            "url": "http://localhost:8080",
        }],
    }
    legacy_snapshot = copy.deepcopy(legacy)
    migrated, pinned = app_config_from_mapping(legacy, wallhaven_api_key=None)
    assert pinned is True
    assert migrated.server["litellm_port"] == _LITELLM_PORT_LEGACY
    assert migrated.server is not legacy["server"]
    assert "id" in migrated.agents[0]
    assert migrated.agents[0] is not legacy["agents"][0]
    assert migrated.backends[0]["name"] == "local-rkllama"
    assert migrated.backends[0]["url"] == "http://localhost:7833"
    assert migrated.backends is not legacy["backends"]
    assert legacy == legacy_snapshot


@pytest.mark.asyncio
async def test_validate_only_leaves_config_file_unchanged(client, tmp_data_dir):
    """PUT ?validate_only=true checks and does not write config.yaml."""
    path = tmp_data_dir / "config.yaml"
    before = path.read_bytes()

    resp = await client.get("/api/config")
    assert resp.status_code == 200, resp.text
    put = await client.put(
        "/api/config?validate_only=true",
        json={"yaml": resp.json()["yaml"]},
    )
    assert put.status_code == 200, put.text
    assert put.json()["status"] == "valid"
    assert path.read_bytes() == before

    bad = await client.put(
        "/api/config?validate_only=true",
        json={"yaml": yaml.dump({
            "server": {"host": "127.0.0.1", "port": 6971},
            "backends": [{"name": "bad", "type": "unsupported", "url": "http://127.0.0.1:9"}],
            "wake_budget": {"global_default": 7, "per_agent": {}, "per_project": {}},
        })},
    )
    assert bad.status_code == 400, bad.text
    assert path.read_bytes() == before


def test_config_sample_covers_every_appconfig_field():
    """A field added to AppConfig later is covered because the sample iterates fields."""
    names = [f.name for f in dataclasses.fields(AppConfig) if f.name != "config_path"]
    sample = _config_sample()
    assert list(sample) == names

    fresh = AppConfig()
    still_default = [
        name for name in names if getattr(fresh, name) == sample[name]
    ]
    assert not still_default, f"sample used the default for: {still_default}"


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

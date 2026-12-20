"""Build an AppConfig from a parsed config mapping.

``load_config`` and the settings save/restore paths both call
:func:`app_config_from_mapping`. Migrations and defaults live here once, so a
field added to ``AppConfig`` is not applied on read and reset on save.
"""

from __future__ import annotations

import copy
from dataclasses import fields
from pathlib import Path

from tinyagentos import config as config_mod
from tinyagentos.config import AppConfig


def _mapping_or_default(data: dict, key: str, default: dict) -> dict:
    raw = data.get(key)
    if isinstance(raw, dict):
        return dict(raw)
    return copy.deepcopy(default)


def _deep_mapping_or_default(data: dict, key: str, default: dict) -> dict:
    raw = data.get(key)
    if isinstance(raw, dict):
        return copy.deepcopy(raw)
    return copy.deepcopy(default)


def app_config_from_mapping(
    data: dict,
    *,
    config_path: Path | None = None,
    wallhaven_api_key: str | None = None,
) -> tuple[AppConfig, bool]:
    """Turn a parsed config mapping into an AppConfig.

    Returns ``(config, legacy_litellm_port_pinned)``. This function does not
    write the file. ``load_config`` persists the legacy LiteLLM port pin;
    ``PUT /api/config?validate_only=true`` must be able to build a config
    without saving it.

    ``wallhaven_api_key`` is the env value (``WALLHAVEN_API_KEY``). It is
    never read from the mapping and never written to config.yaml. Callers
    pass it so a save re-applies the key the process already has.

    A field this function does not special-case is taken from the mapping
    when the key is present, otherwise the dataclass default stands. That is
    what keeps a field added to ``AppConfig`` later from being dropped.

    The caller's mapping is deep-copied first. Migrations edit ``server``,
    ``agents`` and ``backends`` in place, and later routes edit the stored
    dicts and lists (``wake_budget.per_agent``, metrics, agents). Neither
    those edits nor the copy stored on the returned ``AppConfig`` may change
    the object that was passed in.
    """
    if not isinstance(data, dict):
        raise ValueError("Invalid YAML: expected a mapping at top level")

    # A wrong top-level type would otherwise escape as TypeError or
    # AttributeError deep in the migrations below (for example a list item
    # has no .get, and a null/str/list server is written into AppConfig).
    # Reject it here, before any migration or default is applied, so the
    # caller sees one plain ValueError and PUT /api/config answers 400.
    # ``server`` must be a mapping, ``backends`` and ``agents`` must be lists.
    # None is rejected for all three: a null key is not a usable value, and
    # would otherwise escape as a TypeError deep in the migrations.
    for key in ("server", "backends", "agents"):
        if key not in data:
            continue
        if key == "server":
            if not isinstance(data[key], dict):
                raise ValueError(
                    f"config.yaml: 'server' must be a mapping, "
                    f"got {type(data[key]).__name__}"
                )
        else:
            if not isinstance(data[key], list):
                raise ValueError(
                    f"config.yaml: '{key}' must be a list, "
                    f"got {type(data[key]).__name__}"
                )
            for i, item in enumerate(data[key]):
                if not isinstance(item, dict):
                    raise ValueError(
                        f"config.yaml: '{key}[{i}]' must be a mapping, "
                        f"got {type(item).__name__}"
                    )
    # Detach before any in-place migration and before a field is stored.
    # A shallow copy is not enough: wake_budget.per_agent and similar
    # nested dicts and lists must not stay shared with the caller.
    data = copy.deepcopy(data)

    agents = data.get("agents", [])
    # Back-fill fields added in the worker-failure-handling update so old
    # config files without them get sensible defaults without error.
    for agent in agents:
        config_mod.normalize_agent(agent)

    archive_raw = data.get("archive", {})
    archive_cfg = config_mod.DEFAULT_ARCHIVE_CONFIG.copy()
    if isinstance(archive_raw, dict):
        archive_cfg.update(archive_raw)

    server = data.get("server", config_mod.DEFAULT_CONFIG["server"].copy())
    # ``data`` is already a private copy. Copy ``server`` again so the pin
    # write below is obviously not an edit of whatever object ``data.get``
    # returned, including the default mapping used when the key is absent.
    if isinstance(server, dict):
        server = dict(server)
    # One-time legacy pin: existing installs that predate #795 have no
    # litellm_port in their config. Their incus proxy devices target host
    # port 4000, so we pin to 4000. Fresh installs (no file) record 7834 in
    # load_config and never reach this branch. The caller persists the pin.
    pin_applied = False
    if "litellm_port" not in server:
        server["litellm_port"] = config_mod._LITELLM_PORT_LEGACY
        pin_applied = True
        config_mod.log.info(
            "existing install: pinning LiteLLM host port %d; "
            "new installs use %d, see #795",
            config_mod._LITELLM_PORT_LEGACY,
            config_mod._LITELLM_PORT_NEW,
        )

    backends = data.get("backends", [])
    config_mod._migrate_legacy_rkllama_port(backends)
    config_mod._migrate_legacy_rkllama_backend_name(backends)

    kwargs = {
        "server": server,
        "backends": backends,
        "qmd": data.get("qmd", config_mod.DEFAULT_CONFIG["qmd"].copy()),
        "agents": agents,
        "metrics": data.get("metrics", config_mod.DEFAULT_CONFIG["metrics"].copy()),
        "wake_budget": _deep_mapping_or_default(
            data, "wake_budget", config_mod.DEFAULT_CONFIG["wake_budget"]
        ),
        "container_provisioning": _deep_mapping_or_default(
            data,
            "container_provisioning",
            config_mod.DEFAULT_CONFIG["container_provisioning"],
        ),
        "webhooks": data.get("webhooks", []),
        "archived_agents": data.get("archived_agents", []),
        "archive": archive_cfg,
        "memory_url": data.get("memory_url", "http://localhost:7900"),
        "taosmd_dir": str(data.get("taosmd_dir", "") or ""),
        "taosmd_restart_cmd": str(data.get("taosmd_restart_cmd", "") or ""),
        "github_app_id": str(data.get("github_app_id", "") or ""),
        "lora_ingest_proxy_url": str(data.get("lora_ingest_proxy_url", "") or ""),
        "device": _mapping_or_default(data, "device", {"class": "auto"}),
        "taos_agent": _mapping_or_default(data, "taos_agent", {"framework": "auto"}),
        "mdns_reflector": _mapping_or_default(
            data, "mdns_reflector", {"enabled": False}
        ),
        "mdns": _mapping_or_default(data, "mdns", {"enabled": True}),
        "a2a": _mapping_or_default(data, "a2a", {}),
        "orb": _mapping_or_default(data, "orb", {"catalog_url": ""}),
        "config_path": config_path,
        "wallhaven_api_key": wallhaven_api_key,
    }
    # Any AppConfig field not named above. Present in the mapping: take it.
    # Absent: leave the dataclass default. One loop, no second key list.
    for f in fields(AppConfig):
        if f.name in kwargs or f.name not in data:
            continue
        kwargs[f.name] = data[f.name]

    cfg = AppConfig(**kwargs)
    if "github_app_private_key" in data:
        if not config_mod._deprecation_warned_github_key:
            config_mod._deprecation_warned_github_key = True
            config_mod.log.warning(
                "config.yaml contains github_app_private_key which is no longer "
                "stored in config. The key will be migrated to SecretsStore on "
                "next startup. To configure manually, add a secret named "
                "'github-app-private-key' in the Secrets page."
            )
    return cfg, pin_applied

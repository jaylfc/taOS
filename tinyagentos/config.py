from __future__ import annotations

import asyncio
import copy
import logging
import os as _os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from slugify import slugify

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.providers import ALL_TYPES as VALID_BACKEND_TYPES

log = logging.getLogger(__name__)

VALID_ON_WORKER_FAILURE = {"pause", "fallback", "escalate-immediately"}

_MODEL_ROUTING_VALUES = frozenset({"split", "home", "phone"})

# Module-level flag to emit the github_app_private_key deprecation warning
# only once per process, not on every config reload.
_deprecation_warned_github_key = False

# Port used by LiteLLM on the host side.  Container-internal side is always
# 4000 (the incus proxy device bridges container:4000 -> host:litellm_port).
# New installs record 7834; existing installs that predate the #795 port move
# are pinned to 4000 on first boot after update (see load_config below).
_LITELLM_PORT_NEW = 7834
_LITELLM_PORT_LEGACY = 4000

DEFAULT_CONFIG = {
    "server": {"host": "0.0.0.0", "port": 6969, "browser_proxy_port": 6970, "litellm_port": _LITELLM_PORT_NEW},
    "backends": [],
    "qmd": {"url": "http://localhost:7832"},
    "agents": [],
    "metrics": {"poll_interval": 30, "retention_days": 30},
    "memory_url": "http://localhost:7900",
    "webhooks": [],
    "wake_budget": {"global_default": 2, "per_agent": {}, "per_project": {}},
    "container_provisioning": {
        "quota": 2,
        "threshold": 5,
        "per_agent_quota": {},
        "per_agent_threshold": {},
        "default_image": "images:debian/bookworm",
    },
}

_config_lock = asyncio.Lock()

# Module-level set of agent names that are reserved (in-flight create paths).
# Prevents two concurrent create paths from picking the same slug.
_reserved_agent_slugs: set[str] = set()
_reserved_slugs_lock = asyncio.Lock()


async def reserve_agent_slug(config: "AppConfig", display_name: str) -> str:
    """Reserve a unique agent slug for an in-flight create path.

    Computes a unique slug via ``unique_agent_slug`` while also treating
    currently-reserved names as taken. The reserved slug is added to the
    module-level set so concurrent callers see it as occupied.

    Callers must call ``release_agent_slug`` in a ``finally`` block once the
    agent entry is appended to ``config.agents`` or the create path fails.
    """
    async with _reserved_slugs_lock:
        base = slugify_agent_name(display_name)
        live = {a.get("name") for a in config.agents}
        unique_slug = base
        suffix = 2
        # A suffixed candidate can collide with a live agent or an in-flight
        # reservation, so check both sets on every candidate.
        while unique_slug in live or unique_slug in _reserved_agent_slugs:
            tail = f"-{suffix}"
            unique_slug = base[: MAX_AGENT_SLUG_LEN - len(tail)].rstrip("-") + tail
            suffix += 1
            if suffix > 100:
                raise ValueError("Could not generate a unique agent slug")
        _reserved_agent_slugs.add(unique_slug)
        return unique_slug


def release_agent_slug(name: str) -> None:
    """Release a previously reserved agent slug.

    Safe to call multiple times; does nothing if the name was not reserved.
    """
    _reserved_agent_slugs.discard(name)


DEFAULT_ARCHIVE_CONFIG = {
    # Where completed archive snapshots (and optional tarballs) live.
    # "pool:" means the snapshot lives in-pool alongside the container —
    # zero-copy on btrfs/ZFS, full rsync on dir-backed pools.
    # "path:/abs/path" exports an incus tarball to that directory.
    # "s3://bucket" is reserved (not yet implemented; taOS logs + skips).
    "target": "pool:",
}


@dataclass
class AppConfig:
    server: dict = field(default_factory=lambda: DEFAULT_CONFIG["server"].copy())
    backends: list[dict] = field(default_factory=list)
    qmd: dict = field(default_factory=lambda: DEFAULT_CONFIG["qmd"].copy())
    agents: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=lambda: DEFAULT_CONFIG["metrics"].copy())
    webhooks: list[dict] = field(default_factory=list)
    archived_agents: list[dict] = field(default_factory=list)
    archive: dict = field(default_factory=lambda: DEFAULT_ARCHIVE_CONFIG.copy())
    memory_url: str = "http://localhost:7900"
    wake_budget: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_CONFIG["wake_budget"]))
    container_provisioning: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_CONFIG["container_provisioning"]))
    # Locally-hosted taOSmd deployment hooks for /api/settings/update: the git
    # checkout the running service imports from, and the command that restarts
    # it (e.g. "sudo systemctl restart taosmd"). Both empty on installs where
    # taOSmd is remote or unmanaged; settings-update then reports the skip.
    taosmd_dir: str = ""
    taosmd_restart_cmd: str = ""
    wallhaven_api_key: str | None = None
    github_app_id: str = ""
    # Explicit, opt-in proxy for LoRA Studio's Civitai ingest fetcher only
    # (httpx.AsyncClient(proxy=...) per-request). Empty = direct connection.
    # Nothing else in taOS reads this field or changes its egress behaviour.
    lora_ingest_proxy_url: str = ""
    # The device this controller runs on. ``class`` is "auto" (read from
    # hardware._detect_device_class: the taos-kiosk unit marks a taOSmobile
    # handset), or an operator override: "mobile" / "desktop".
    device: dict = field(default_factory=lambda: {"class": "auto"})
    # The system taOS Agent. ``framework`` is "auto" (picoclaw on a mobile
    # device, opencode elsewhere), or an operator override: "opencode" /
    # "picoclaw". See taos_agent_runtime.decide_framework.
    taos_agent: dict = field(default_factory=lambda: {"framework": "auto"})
    # Bundled mDNS reflector for cast discovery across a container bridge
    # (services/mdns_reflector.py). Opt-in: off unless ``enabled`` is true.
    # Optional ``interfaces`` (names to bridge) and ``silence_window_s``.
    mdns_reflector: dict = field(default_factory=lambda: {"enabled": False})
    #     mDNS publisher for advertising the controller as taos.local on the LAN.
    # Enabled by default; set ``enabled: false`` to disable. Can also be
    # overridden by the TAOS_MDNS=0 environment variable.
    mdns: dict = field(default_factory=lambda: {"enabled": True})
    # A2A bus settings. ``bus_id`` is the logical, fixed name of the bus (never
    # derived from the host); it becomes the ``aud`` of human assertions and
    # must equal the bus's own bus_id. Env TAOS_A2A_BUS_ID overrides it.
    a2a: dict = field(default_factory=dict)
    # Orb catalog settings. ``catalog_url`` is the base URL of the signed Orb
    # catalog (https only; empty = cache only, no remote fetch).
    orb: dict = field(default_factory=lambda: {"catalog_url": ""})
    # Where the agent's work runs: ``split`` (default -- phone for commands,
    # reads and state checks, home GPU for edits, state changes, multi-step
    # tasks and long conversations), ``home`` (everything to the home GPU when
    # reachable, queued offline, phone only if the person asks), or ``phone``
    # (everything on the phone). See tinyagentos.model_routing.
    model_routing: str = "split"
    config_path: Path | None = None

    def to_dict(self) -> dict:
        d = {
            "server": self.server,
            "backends": self.backends,
            "qmd": self.qmd,
            "agents": self.agents,
            "metrics": self.metrics,
            "wake_budget": self.wake_budget,
        }
        if self.webhooks:
            d["webhooks"] = self.webhooks
        if self.archived_agents:
            d["archived_agents"] = self.archived_agents
        archive_target = (self.archive or {}).get("target", "pool:")
        if archive_target != "pool:":
            d["archive"] = self.archive
        if self.memory_url != "http://localhost:7900":
            d["memory_url"] = self.memory_url
        if self.taosmd_dir:
            d["taosmd_dir"] = self.taosmd_dir
        if self.taosmd_restart_cmd:
            d["taosmd_restart_cmd"] = self.taosmd_restart_cmd
        if self.github_app_id:
            d["github_app_id"] = self.github_app_id
        if self.lora_ingest_proxy_url:
            d["lora_ingest_proxy_url"] = self.lora_ingest_proxy_url
        if (self.device or {}).get("class", "auto") != "auto":
            d["device"] = self.device
        if (self.taos_agent or {}).get("framework", "auto") != "auto":
            d["taos_agent"] = self.taos_agent
        if (self.mdns_reflector or {}) != {"enabled": False}:
            d["mdns_reflector"] = self.mdns_reflector
        if self.mdns != {"enabled": True}:
            d["mdns"] = self.mdns
        if self.a2a:
            d["a2a"] = self.a2a
        if self.orb != {"catalog_url": ""}:
            d["orb"] = self.orb
        if self.model_routing != "split":
            d["model_routing"] = self.model_routing
        return d

# rkllama's taOS default port moved from the upstream 8080 to 7833. Installs
# seeded before that switch kept a stale ``localhost:8080`` provider URL, so the
# Providers page and live model discovery point at a dead port (#1697). We heal
# only the auto-seeded localhost default, never a deliberately-set custom host.
_LEGACY_RKLLAMA_URLS = frozenset(
    {"http://localhost:8080", "http://127.0.0.1:8080"}
)


def _migrate_legacy_rkllama_port(backends: list[dict]) -> None:
    """Rewrite a stale ``rkllama`` provider URL from the legacy :8080 to :7833
    in place (#1697). Idempotent and targeted: only the auto-seeded localhost
    default is touched."""
    for b in backends:
        if b.get("type") != "rkllama":
            continue
        url = (b.get("url") or "").rstrip("/")
        if url in _LEGACY_RKLLAMA_URLS:
            b["url"] = url.replace(":8080", ":7833")
            log.info(
                "migrating rkllama provider %r from legacy :8080 to :7833 (#1697)",
                b.get("name"),
            )


def _migrate_legacy_rkllama_backend_name(backends: list[dict]) -> None:
    """Rename the auto-seeded rkllama backend ``local-npu`` to ``local-rkllama``
    in place (#1710).

    LiteLLM registers an installed local chat model only when a backend named
    ``local-<service-id>`` exists whose service-id matches the
    ``requires.backends[].id`` the model's manifest declares. Every RKLLM model
    manifest declares ``id: rkllama``, but the shipped seed named the backend
    ``local-npu`` (service-id ``npu``), which never matches. The result is that
    an installed RKLLM chat model gets no LiteLLM alias and an agent selecting
    it receives no output. Renaming to ``local-rkllama`` makes the service-id
    ``rkllama`` and restores the match. Idempotent and targeted: only the
    legacy-named rkllama default is touched, and it collapses the boot-time
    dedup collision with auto_register's own ``local-rkllama``."""
    for b in backends:
        if b.get("type") == "rkllama" and b.get("name") == "local-npu":
            b["name"] = "local-rkllama"
            log.info(
                "migrating rkllama backend name local-npu to local-rkllama so "
                "installed RKLLM models resolve in LiteLLM (#1710)",
            )


def _model_routing_value(value) -> str:
    """Return *value* if it is a valid model_routing, else the default."""
    if isinstance(value, str) and value in _MODEL_ROUTING_VALUES:
        return value
    return "split"


def load_config(path: Path) -> AppConfig:
    # Wallhaven API key is env-only (never written to config.yaml).
    # Read it once before any branching so both fresh-install and
    # existing-config paths pick it up.
    wallhaven_api_key: str | None = _os.environ.get("WALLHAVEN_API_KEY") or None

    if not path.exists():
        # Fresh install: build defaults with litellm_port explicitly recorded
        # so the choice is durable and never falls back to a hardcoded default.
        cfg = AppConfig(
            config_path=path,
            wallhaven_api_key=wallhaven_api_key,
        )
        cfg.server.setdefault("litellm_port", _LITELLM_PORT_NEW)
        return cfg
    text = path.read_text()
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML: {e}")
    if not isinstance(data, dict):
        raise ValueError("Invalid YAML: expected a mapping at top level")
    agents = data.get("agents", [])
    # Back-fill fields added in the worker-failure-handling update so old
    # config files without them get sensible defaults without error.
    for agent in agents:
        normalize_agent(agent)
    archive_raw = data.get("archive", {})
    archive_cfg = DEFAULT_ARCHIVE_CONFIG.copy()
    if isinstance(archive_raw, dict):
        archive_cfg.update(archive_raw)
    server = data.get("server", DEFAULT_CONFIG["server"].copy())
    # One-time legacy pin: existing installs that predate #795 have no
    # litellm_port in their config.  Their incus proxy devices target host
    # port 4000, so we must pin to 4000 and persist it now.  Fresh installs
    # (path didn't exist above) get 7834 recorded at creation.
    _pin_applied = False
    if "litellm_port" not in server:
        server["litellm_port"] = _LITELLM_PORT_LEGACY
        _pin_applied = True
        log.info(
            "existing install: pinning LiteLLM host port %d; "
            "new installs use %d, see #795",
            _LITELLM_PORT_LEGACY, _LITELLM_PORT_NEW,
        )
    backends = data.get("backends", [])
    _migrate_legacy_rkllama_port(backends)
    _migrate_legacy_rkllama_backend_name(backends)
    cfg = AppConfig(
        server=server,
        backends=backends,
        qmd=data.get("qmd", DEFAULT_CONFIG["qmd"].copy()),
        agents=agents,
        metrics=data.get("metrics", DEFAULT_CONFIG["metrics"].copy()),
        wake_budget=copy.deepcopy(
            data["wake_budget"]
            if isinstance(data.get("wake_budget"), dict)
            else DEFAULT_CONFIG["wake_budget"]
        ),
        webhooks=data.get("webhooks", []),
        archived_agents=data.get("archived_agents", []),
        archive=archive_cfg,
        memory_url=data.get("memory_url", "http://localhost:7900"),
        taosmd_dir=str(data.get("taosmd_dir", "") or ""),
        taosmd_restart_cmd=str(data.get("taosmd_restart_cmd", "") or ""),
        github_app_id=str(data.get("github_app_id", "") or ""),
        lora_ingest_proxy_url=str(data.get("lora_ingest_proxy_url", "") or ""),
        device=dict(data["device"]) if isinstance(data.get("device"), dict) else {"class": "auto"},
        taos_agent=(
            dict(data["taos_agent"]) if isinstance(data.get("taos_agent"), dict)
            else {"framework": "auto"}
        ),
        mdns_reflector=(
            dict(data["mdns_reflector"]) if isinstance(data.get("mdns_reflector"), dict)
            else {"enabled": False}
        ),
        mdns=(
            dict(data["mdns"]) if isinstance(data.get("mdns"), dict)
            else {"enabled": True}
        ),
        a2a=dict(data["a2a"]) if isinstance(data.get("a2a"), dict) else {},
        orb=(
            dict(data["orb"]) if isinstance(data.get("orb"), dict)
            else {"catalog_url": ""}
        ),
        model_routing=_model_routing_value(data.get("model_routing")),
        config_path=path,
        wallhaven_api_key=wallhaven_api_key,
    )
    if "github_app_private_key" in data:
        global _deprecation_warned_github_key
        if not _deprecation_warned_github_key:
            _deprecation_warned_github_key = True
            log.warning(
                "config.yaml contains github_app_private_key which is no longer "
                "stored in config. The key will be migrated to SecretsStore on "
                "next startup. To configure manually, add a secret named "
                "'github-app-private-key' in the Secrets page."
            )
    if _pin_applied:
        save_config(cfg, path)
    return cfg

AGENT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

# Container names are ``taos-agent-<slug>``; 63 chars is the slug budget that
# keeps the whole name inside the hostname limit.
MAX_AGENT_SLUG_LEN = 63

def validate_agent_name(name: str) -> str | None:
    """Validate agent display name. Accepts any non-empty string up to 64
    characters. The display name is what the user sees; for container and
    path operations, callers should derive a safe slug via
    ``slugify_agent_name``.
    """
    if not name or not name.strip():
        return "Agent name cannot be empty"
    if len(name) > 64:
        return "Agent name must be 64 characters or fewer"
    # Ensure the name produces a non-empty slug — otherwise we can't make
    # a container out of it (e.g. pure emoji or pure whitespace).
    if not slugify_agent_name(name):
        return "Agent name must contain at least one letter or number"
    return None


def slugify_agent_name(name: str) -> str:
    """Derive a container-safe slug from a free-form agent display name.

    This is the single slug implementation on the Python side; everything
    that needs an agent slug (including
    ``agent_registry_store._slugify``) routes through it.

    Transliterates to ASCII first, then lowercases, replaces any run of
    non-alphanumeric characters with a single hyphen, trims hyphens, and
    truncates to :data:`MAX_AGENT_SLUG_LEN`. Returns an empty string if
    nothing survives — callers should handle that case.

    Transliteration is what lets a name written in a non-Latin script be
    used at all: the previous ASCII-only character class deleted every
    such code point *before* the emptiness check, so "我的代理" slugged to
    "" and ``validate_agent_name`` rejected it as containing no letter or
    number. It also stops accents being dropped rather than folded
    ("résumé" was "r-sum", now "resume").

    Only ever call this at creation time. Re-deriving the slug of an
    existing row would change that agent's identity, since rows created
    before this transliterates were slugged by the ASCII-only rule.

    Examples:
        "Mary's Coding Buddy" -> "mary-s-coding-buddy"
        "🚀 Alpha v2" -> "alpha-v2"
        "Agent_42!" -> "agent-42"
        "我的代理" -> "wo-de-dai-li"
        "Агент Иванов" -> "agent-ivanov"
    """
    return slugify(name, max_length=MAX_AGENT_SLUG_LEN)


def unique_agent_slug(config: "AppConfig", display_name: str) -> str:
    """Slugify display_name and append -2, -3, … until the slug is unique.

    Checks for collisions against config.agents by matching the ``name``
    field, mirroring the semantics of agent_db.find_agent.

    The base is re-trimmed for every suffix so ``<base>-<n>`` still fits
    :data:`MAX_AGENT_SLUG_LEN`; appending to an already-63-char slug would
    overrun the very container-name limit the truncation exists to respect.

    Raises ValueError if no unique slug can be found within 100 attempts.
    """
    slug = slugify_agent_name(display_name)
    unique_slug = slug
    suffix = 2
    while any(a.get("name") == unique_slug for a in config.agents):
        tail = f"-{suffix}"
        unique_slug = slug[: MAX_AGENT_SLUG_LEN - len(tail)].rstrip("-") + tail
        suffix += 1
        if suffix > 100:
            raise ValueError("Could not generate a unique agent slug")
    return unique_slug


def _default_on_worker_failure(agent: dict) -> str:
    """Return the default on_worker_failure policy for an agent dict.

    Defaults to "fallback" when at least one fallback model is configured,
    "pause" otherwise.
    """
    if agent.get("fallback_models"):
        return "fallback"
    return "pause"


def normalize_agent(agent: dict) -> dict:
    """Apply defaults for fields added in successive updates.

    Safe to call on old config dicts that predate any of these fields.
    Mutates and returns the same dict so callers can do::

        normalize_agent(agent_dict)

    or::

        agent = normalize_agent({...})
    """
    import uuid as _uuid
    if not agent.get("id"):
        agent["id"] = _uuid.uuid4().hex[:12]
    if "fallback_models" not in agent:
        agent["fallback_models"] = []
    if "on_worker_failure" not in agent:
        agent["on_worker_failure"] = _default_on_worker_failure(agent)
    if "paused" not in agent:
        agent["paused"] = False
    # KV cache quantization config for this agent's inference calls. Split
    # into separate K and V fields plus a boundary-layer protect count
    # because research (NexusQuant llama.cpp#21591, Ziskind empirical)
    # shows symmetric K/V is a quality landmine and asymmetric Q8K + T3V
    # is the safe default, with Qwen2.5 specifically needing a 2-layer
    # fp16 boundary protection to survive turbo K quants.
    #
    # Defaults to fp16/fp16/0 so old configs and new configs with no
    # explicit preference behave identically. Values are free-form strings,
    # validated by the worker capability probe (the source of truth for
    # what the currently-loaded backend actually supports).
    #
    # The old single kv_cache_quant field is read as both _k and _v to keep
    # rolling updates safe. New writes always use the split fields.
    #
    # TODO: thread these fields through to the inference call path once
    # the first backend with real KV quant support lands. The call site is
    # tinyagentos/clients/ (or wherever the per-agent LLM client is
    # constructed). Track in #144.
    legacy = agent.pop("kv_cache_quant", None)
    if "kv_cache_quant_k" not in agent:
        agent["kv_cache_quant_k"] = legacy if legacy else "fp16"
    if "kv_cache_quant_v" not in agent:
        agent["kv_cache_quant_v"] = legacy if legacy else "fp16"
    if "kv_cache_quant_boundary_layers" not in agent:
        agent["kv_cache_quant_boundary_layers"] = 0
    agent.setdefault("soul_md", "")
    agent.setdefault("agent_md", "")
    agent.setdefault("memory_plugin", "taosmd")
    agent.setdefault("memory_config", None)  # device_id + tier_id; None -> use global taosmd_default.json
    agent.setdefault("memory_mode", "both")  # "both" | "framework" | "taosmd"
    agent.setdefault("source_persona_id", None)
    # False for pre-existing rows; new deploys flip to True explicitly.
    agent.setdefault("migrated_to_v2_personas", False)
    agent.setdefault("framework_version_tag", None)
    agent.setdefault("framework_version_sha", None)
    agent.setdefault("framework_update_status", "idle")
    agent.setdefault("framework_update_started_at", None)
    agent.setdefault("framework_update_last_error", None)
    agent.setdefault("framework_last_snapshot", None)
    agent.setdefault("bootstrap_last_seen_at", None)
    return agent

def save_config(config: AppConfig, path: Path) -> None:
    # config.yaml holds the entire install, and this runs on the _pin_applied
    # path at boot -- the window a first-boot power cut is most likely to hit.
    # atomic_io fsyncs the temp file and the parent directory, so a crash
    # leaves the complete old config or the complete new one, never a
    # NUL-filled one; its randomised temp name also keeps a second writer
    # (save_config is reachable outside save_config_locked's per-process
    # asyncio.Lock) from sharing one temp inode.
    atomic_write_text(
        path, yaml.dump(config.to_dict(), default_flow_style=False, sort_keys=False)
    )

async def save_config_locked(config: AppConfig, path: Path) -> None:
    async with _config_lock:
        save_config(config, path)

def auto_register_from_manifest(
    manifest_path: Path,
    config: "AppConfig",
    *,
    hardware_profile: object | None = None,
) -> bool:
    """Read a service manifest and add a backend entry to config if not already present.

    Returns True if a new entry was added, False if already registered or skipped.

    Supports two manifest formats:
    - Flat format: top-level ``type`` is the backend type, ``default_url`` is the URL.
    - Catalog format: ``type: service`` with ``lifecycle.backend_type`` and
      ``lifecycle.default_url`` (used by existing app-catalog manifests).

    When ``hardware_profile`` is supplied, the manifest's ``hardware_tiers``
    block is checked: if every declared tier is ``unsupported`` (or no
    matching tier survives the ladder match in
    :func:`tinyagentos.cluster.capabilities.tier_compatible`), the entry
    is **skipped** rather than registered. Stops e.g. rk-llama.cpp from
    auto-registering on x86 hardware.
    """
    data = yaml.safe_load(manifest_path.read_text())
    lifecycle = data.get("lifecycle", {})

    # Resolve backend_type and default_url: for catalog manifests (type: service)
    # the actual backend type and URL live under the lifecycle block.
    # For flat manifests the top-level fields are used directly.
    top_type = data.get("type", "")
    is_catalog = top_type == "service"
    backend_type = lifecycle.get("backend_type") or (top_type if not is_catalog else "")
    default_url = (lifecycle.get("default_url") if is_catalog else None) or data.get("default_url", "")
    name = f"local-{data.get('id', backend_type)}"

    # Infrastructure services (e.g. gitea, code-server) have no backend_type — skip them.
    if not backend_type:
        return False

    # Reject backend types we don't have an adapter for. Otherwise the
    # entry survives in config.backends and every health-check round
    # raises ValueError in get_adapter() — a single bad manifest takes
    # the /api/backends endpoint with it. Better to surface this loudly
    # at startup than to limp along with a 500-ing endpoint.
    if backend_type not in VALID_BACKEND_TYPES:
        import logging
        logging.getLogger(__name__).warning(
            "auto_register_from_manifest: skipping %s — backend_type %r is not "
            "in VALID_BACKEND_TYPES %s. Update the manifest's lifecycle.backend_type "
            "or register an adapter in backend_adapters.py.",
            name, backend_type, sorted(VALID_BACKEND_TYPES),
        )
        return False

    # Hardware compat check: skip the entry if the manifest declares
    # hardware_tiers and none are compatible with this controller's tier.
    # Reuses the ladder logic from tier_compatible() — bigger workers
    # inherit smaller-tier compatibility, so a 16gb CUDA worker matches
    # a manifest declaring ``x86-cuda-12gb: full``. Manifests with no
    # hardware_tiers block (rare for service manifests, common for
    # generic infra) are accepted as-is — opt-in gating only.
    if hardware_profile is not None:
        tiers = data.get("hardware_tiers") or {}
        if isinstance(tiers, dict) and tiers:
            from tinyagentos.cluster.capabilities import (
                tier_compatible,
                worker_tier_id,
            )
            hw_dict = getattr(hardware_profile, "hardware", None) or {}
            controller_tier = worker_tier_id(hw_dict)
            any_compatible = False
            for manifest_tier, tier_val in tiers.items():
                if not tier_compatible(controller_tier, manifest_tier):
                    continue
                # Treat 'unsupported' as a hard no even if the tier matches.
                if isinstance(tier_val, str) and tier_val == "unsupported":
                    continue
                if isinstance(tier_val, dict) and tier_val.get("unsupported") is True:
                    continue
                any_compatible = True
                break
            if not any_compatible:
                import logging
                logging.getLogger(__name__).info(
                    "auto_register_from_manifest: skipping %s — controller tier %s "
                    "doesn't match any compatible entry in %s. Hardware-incompatible "
                    "manifests stay un-registered so the Providers list and Store "
                    "don't show services that can't actually run here.",
                    name, controller_tier, sorted(tiers.keys()),
                )
                return False

    if any(b.get("name") == name for b in config.backends):
        return False

    # keep_alive_minutes: 0 means "never auto-stop" (always on).
    # Downstream consumers must check `== 0` or `is not None`, NOT truthiness,
    # because 0 is a valid and intentional value.
    entry: dict = {
        "name": name,
        "type": backend_type,
        "url": default_url,
        "priority": 99,
        "enabled": True,
        "auto_manage": lifecycle.get("auto_manage", False),
        "keep_alive_minutes": lifecycle.get("keep_alive_minutes", 10),
    }
    if lifecycle.get("start_cmd"):
        entry["start_cmd"] = lifecycle["start_cmd"]
    if lifecycle.get("stop_cmd"):
        entry["stop_cmd"] = lifecycle["stop_cmd"]
    if lifecycle.get("startup_timeout_seconds") is not None:
        entry["startup_timeout_seconds"] = lifecycle["startup_timeout_seconds"]
    # ttl_seconds (#62): per-backend override of the scheduler's
    # per-class idle TTLs for individual model unloads. Distinct from
    # keep_alive_minutes above, which stops the whole service.
    if lifecycle.get("ttl_seconds") is not None:
        entry["ttl_seconds"] = lifecycle["ttl_seconds"]
    if isinstance(lifecycle.get("lazy"), dict):
        # Lazy lifecycle wrapper (#63): lazy_backend_wiring builds a
        # LazyBackendProxy from this block at app startup. Carried verbatim;
        # the wiring validates it and skips malformed blocks.
        entry["lazy"] = lifecycle["lazy"]

    config.backends.append(entry)
    return True


def validate_config(config: AppConfig) -> list[str]:
    errors = []
    if config.model_routing not in _MODEL_ROUTING_VALUES:
        errors.append(
            f"model_routing: must be one of {sorted(_MODEL_ROUTING_VALUES)}, "
            f"got {config.model_routing!r}"
        )
    for i, b in enumerate(config.backends):
        if "url" not in b:
            errors.append(f"backends[{i}]: missing 'url'")
        if b.get("type") not in VALID_BACKEND_TYPES:
            errors.append(f"backends[{i}]: invalid type '{b.get('type')}', must be one of {VALID_BACKEND_TYPES}")
    seen_agents = set()
    for i, a in enumerate(config.agents):
        name = a.get("name", "")
        if name in seen_agents:
            errors.append(f"agents[{i}]: duplicate agent name '{name}'")
        seen_agents.add(name)
        owf = a.get("on_worker_failure")
        if owf is not None and owf not in VALID_ON_WORKER_FAILURE:
            errors.append(
                f"agents[{i}]: invalid on_worker_failure '{owf}', "
                f"must be one of {sorted(VALID_ON_WORKER_FAILURE)}"
            )
        fb = a.get("fallback_models")
        if fb is not None and not isinstance(fb, list):
            errors.append(f"agents[{i}]: fallback_models must be a list")
    wb = config.wake_budget
    if wb is None:
        return errors
    if not isinstance(wb, dict):
        errors.append("wake_budget must be a mapping")
        return errors
    raw_gd = wb.get("global_default", 2)
    if isinstance(raw_gd, bool) or not isinstance(raw_gd, int):
        errors.append("wake_budget.global_default must be an integer")
    elif raw_gd < 0:
        errors.append("wake_budget.global_default must be >= 0")
    for section in ("per_agent", "per_project"):
        bucket = wb.get(section)
        if bucket is None:
            continue
        if not isinstance(bucket, dict):
            errors.append(f"wake_budget.{section} must be a mapping")
            continue
        for key, val in bucket.items():
            if isinstance(val, bool):
                errors.append(f"wake_budget.{section}[{key!r}] must be an integer")
                continue
            if not isinstance(val, int):
                errors.append(f"wake_budget.{section}[{key!r}] must be an integer")
                continue
            if val < 0:
                errors.append(f"wake_budget.{section}[{key!r}] must be >= 0")
    return errors

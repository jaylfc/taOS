"""Flag, lazy construction and wiring of the broker from ``app.state``."""
from __future__ import annotations

import logging

from tinyagentos.gpu_queue_flag import gpu_queue_mode

logger = logging.getLogger(__name__)


def queue_enabled() -> bool:
    return gpu_queue_mode() == "on"


def _worker_token_for(spec) -> str | None:
    # taos-worker:// endpoints are authenticated by the worker gate; the
    # controller must not send a controller-side token.
    url = getattr(spec, "url", None) or ""
    ctl = getattr(spec, "ctl_url", None) or ""
    if str(url).startswith("taos-worker://") or str(ctl).startswith("taos-worker://"):
        return None
    return "needs-secret"


async def _build_adapters(app, specs):
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
    adapters = {}
    for s in specs:
        if s.kind == "strata-ctl":
            token = None
            if _worker_token_for(s) is not None and s.token_secret:
                sec = await app.state.secrets.get(s.token_secret, source="gpu-broker")
                if not sec:
                    raise RuntimeError(f"secret {s.token_secret!r} for engine {s.name} is not set")
                token = sec["value"]
            adapters[s.name] = StrataCtlAdapter(s, token)
        else:
            tok = None
            if s.ctl_url and _worker_token_for(s) is not None and s.ctl_token_secret:
                sec = await app.state.secrets.get(s.ctl_token_secret, source="gpu-broker")
                if not sec:
                    raise RuntimeError(f"secret {s.ctl_token_secret!r} for comfy-ctl of {s.name} is not set")
                tok = sec["value"]
            adapters[s.name] = ComfyUIAdapter(s, ctl_token=tok)
    return adapters


def build_adapters_for_specs(specs: list[dict], token_lookup=None):
    """Build adapters from raw spec dicts (for worker-service records/tests)."""
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
    from tinyagentos.gpu_broker.registry import EngineSpec
    out = {}
    for raw in specs:
        s = EngineSpec(**raw) if not isinstance(raw, EngineSpec) else raw
        if s.kind == "strata-ctl":
            token = None
            if _worker_token_for(s) is not None and s.token_secret and token_lookup:
                sec = token_lookup(s.token_secret)
                token = sec["value"] if isinstance(sec, dict) else sec
            out[s.name] = StrataCtlAdapter(s, token)
        else:
            tok = None
            if s.ctl_url and _worker_token_for(s) is not None and s.ctl_token_secret and token_lookup:
                sec = token_lookup(s.ctl_token_secret)
                tok = sec["value"] if isinstance(sec, dict) else sec
            out[s.name] = ComfyUIAdapter(s, ctl_token=tok)
    return out


def reconcile_worker_service_adapters(target, records: list[dict], token_lookup=None) -> dict:
    """Add/drop worker-service adapters to match cluster service records.

    Accepts either an app (with state.gpu_broker) or a broker-like object.
    """
    broker = getattr(getattr(target, "state", None), "gpu_broker", None) or target
    adapters = getattr(broker, "adapters", None)
    if adapters is None:
        return {"added": [], "removed": []}
    from tinyagentos.gpu_broker.registry import EngineSpec
    wanted: dict[str, EngineSpec] = {}
    for rec in records:
        if rec.get("status") != "online":
            continue
        kind = rec.get("kind")
        if kind not in ("comfyui", "strata-ctl", "stable-diffusion", "openai"):
            continue
        url = rec.get("url")
        spec = EngineSpec(name=rec["id"], kind=kind, url=url, ctl_url=url if rec.get("control") else None,
                          gpu=",".join(rec.get("cards") or []) or "0", worker=rec.get("host"))
        wanted[rec["id"]] = spec
    added, removed = [], []
    for name, spec in wanted.items():
        if name in adapters:
            continue
        built = build_adapters_for_specs([spec], token_lookup=token_lookup)
        adapters.update(built)
        if hasattr(broker, "specs"):
            broker.specs = list(getattr(broker, "specs", [])) + [spec]
        added.append(name)
    for name in list(adapters.keys()):
        if name.startswith("svc-") and name not in wanted:
            store = getattr(broker, "store", None)
            active = []
            if store is not None and hasattr(store, "active_jobs"):
                try:
                    active = store.active_jobs()
                except Exception:
                    active = []
            running = any(getattr(j, "engine", None) == name for j in active)
            if running:
                continue
            del adapters[name]
            if hasattr(broker, "specs"):
                broker.specs = [s for s in broker.specs if getattr(s, "name", None) != name]
            removed.append(name)
    return {"added": added, "removed": removed}


async def get_broker(app):
    """The app's broker, built on first use from config. None when engines are not configured."""
    existing = getattr(app.state, "gpu_broker", None)
    if existing is not None:
        return existing
    from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
    from tinyagentos.gpu_broker.card_source import cards_for
    from tinyagentos.gpu_broker.chat_post import ChatImagePoster
    from tinyagentos.gpu_broker.engine_kinds import ENGINE_KINDS
    from tinyagentos.gpu_broker.queue_config import load as load_queue_config
    from tinyagentos.gpu_broker.registry import image_engine_names, parse_engine_specs
    from tinyagentos.gpu_broker.placement_service import get_placement_store
    from tinyagentos.gpu_probe import probe_gpus

    server = getattr(app.state.config, "server", None) or {}
    specs = parse_engine_specs(server)
    timings = BrokerTimings(**server.get("gpu_queue_timings", {}))
    # this host's probe, or the cards of the cluster worker the engines run on; engines on
    # two hosts refuse here, before anything is built
    cards = cards_for(specs, getattr(app.state, "cluster_manager", None), timings.worker_sample_max_age_s,
                      probe_gpus)
    image_engine = server.get("gpu_image_engine") or next(iter(image_engine_names(specs)), None)
    if not any(s.name == image_engine for s in specs):
        return None
    adapters = await _build_adapters(app, specs)
    # The queue store is built, initialised and closed by the app lifespan.
    store = app.state.gpu_queue_store
    placement = await get_placement_store(app)
    poster = ChatImagePoster(data_dir=app.state.data_dir, chat_messages=app.state.chat_messages,
                             chat_channels=app.state.chat_channels, chat_hub=app.state.chat_hub)
    default = next((s.name for s in specs if s.default), None)
    broker = GpuBroker(store=store, placement=placement, adapters=adapters, probe=cards,
                       image_engine=image_engine, default_engine=default, poster=poster, timings=timings)
    await load_queue_config(broker)  # settings changed in taOStask / taosctl survive a restart
    broker.start()
    app.state.gpu_broker = broker
    return broker

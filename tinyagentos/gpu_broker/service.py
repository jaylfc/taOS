"""Flag, lazy construction and wiring of the broker from ``app.state``."""
from __future__ import annotations

import inspect
import logging

from tinyagentos.gpu_queue_flag import gpu_queue_mode

logger = logging.getLogger(__name__)


def queue_enabled() -> bool:
    return gpu_queue_mode() == "on"


def _is_worker_url(url: str | None) -> bool:
    return str(url or "").startswith("taos-worker://")


async def build_adapters(app, specs, *, token_lookup=None) -> dict:
    """Single adapter builder for both hand-written and worker-hosted specs."""
    from tinyagentos.gpu_broker.engine_kinds import ENGINE_KINDS
    from tinyagentos.gpu_broker.registry import EngineSpec

    async def _read_secret(secret: str | None, used_for: str, *, worker_url: bool) -> str | None:
        if worker_url:
            return None
        if not secret:
            raise RuntimeError(f"secret {secret!r} for {used_for} is not set")
        if token_lookup is not None:
            sec = token_lookup(secret)
            if inspect.isawaitable(sec):
                sec = await sec
        else:
            secrets = getattr(getattr(app, "state", None), "secrets", None)
            sec = await secrets.get(secret, source="gpu-broker") if secrets else None
        if not sec:
            raise RuntimeError(f"secret {secret!r} for {used_for} is not set")
        return sec["value"] if isinstance(sec, dict) else sec

    adapters: dict = {}
    for raw in specs:
        s = EngineSpec(**raw) if not isinstance(raw, EngineSpec) else raw
        kind_entry = ENGINE_KINDS.get(s.kind)
        if kind_entry is None:
            continue
        url_for_ctl = s.url if kind_entry.url_is_ctl else s.ctl_url
        worker_ctl = _is_worker_url(url_for_ctl)

        async def token(secret: str | None, used_for: str, _w=worker_ctl) -> str | None:
            return await _read_secret(secret, used_for, worker_url=_w)

        adapters[s.name] = await kind_entry.build(s, token)
    return adapters


def _spec_from_service_record(rec: dict):
    """Map an online cluster_services record to an EngineSpec, or None if record-only."""
    from tinyagentos.gpu_broker.engine_kinds import ENGINE_KINDS
    from tinyagentos.gpu_broker.registry import EngineSpec

    if rec.get("status") != "online":
        return None
    kind = rec.get("kind")
    if kind not in ENGINE_KINDS:
        return None
    cards = rec.get("cards") or []
    if len(cards) == 0:
        return None
    if len(cards) > 1:
        logger.warning(
            "cluster service %s on %s spans %d cards; refusing broker adapter until card sets are supported",
            rec.get("id"), rec.get("host"), len(cards),
        )
        return None
    url = rec.get("url")
    return EngineSpec(
        name=rec["id"],
        kind=kind,
        url=url,
        ctl_url=url if rec.get("control") else None,
        gpu=cards[0],
        worker=rec.get("host"),
        label=rec.get("label") or None,
    )


async def _engines_with_running_jobs(broker) -> set[str]:
    busy: set[str] = set()
    store = getattr(broker, "store", None)
    live = getattr(broker, "live", None)
    if store is not None and live:
        for jid in list(live):
            try:
                job = await store.get_job(jid)
            except Exception:
                job = None
            if job is not None and getattr(job, "engine", None):
                busy.add(job.engine)
    if store is not None and hasattr(store, "active_jobs"):
        try:
            active = store.active_jobs()
            if inspect.isawaitable(active):
                active = await active
            for job in active or []:
                if getattr(job, "engine", None):
                    busy.add(job.engine)
        except Exception:
            pass
    return busy


def _spec_signature(spec) -> tuple:
    return (
        getattr(spec, "kind", None),
        getattr(spec, "url", None),
        getattr(spec, "ctl_url", None),
        getattr(spec, "gpu", None),
        getattr(spec, "worker", None),
    )


async def reconcile_worker_service_adapters(target, records: list[dict], token_lookup=None) -> dict:
    """Add, update or drop worker-service adapters to match cluster service records.

    Accepts either an app (with state.gpu_broker) or a broker-like object.
    Enforces the one-host broker rule and never replaces or drops an adapter
    while a job is live on it.
    """
    broker = getattr(getattr(target, "state", None), "gpu_broker", None) or target
    adapters = getattr(broker, "adapters", None)
    if adapters is None:
        return {"added": [], "updated": [], "removed": []}

    # Determine the single host this broker serves (existing non-empty worker host, else first eligible record).
    broker_host: str | None = None
    for a in adapters.values():
        w = getattr(getattr(a, "spec", None), "worker", None)
        if w:
            broker_host = w
            break

    wanted: dict = {}
    for rec in records:
        spec = _spec_from_service_record(rec)
        if spec is None:
            continue
        if broker_host is None:
            broker_host = spec.worker
        elif spec.worker and spec.worker != broker_host:
            logger.warning(
                "cluster service %s on worker %s skipped: broker is bound to host %s",
                spec.name, spec.worker, broker_host,
            )
            continue
        wanted[spec.name] = spec

    busy = await _engines_with_running_jobs(broker)
    added, updated, removed = [], [], []
    app_arg = target if hasattr(target, "state") else None

    for name, spec in wanted.items():
        cur = adapters.get(name)
        if cur is None:
            built = await build_adapters(app_arg, [spec], token_lookup=token_lookup)
            adapters.update(built)
            added.append(name)
        elif _spec_signature(getattr(cur, "spec", None)) != _spec_signature(spec):
            if name in busy:
                continue
            built = await build_adapters(app_arg, [spec], token_lookup=token_lookup)
            adapters.update(built)
            updated.append(name)

    for name in list(adapters.keys()):
        if name.startswith("svc-") and name not in wanted:
            if name in busy:
                continue
            del adapters[name]
            removed.append(name)

    return {"added": added, "updated": updated, "removed": removed}


async def get_broker(app):
    """The app's broker, built on first use from config and online cluster_services."""
    existing = getattr(app.state, "gpu_broker", None)
    if existing is not None:
        return existing
    from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
    from tinyagentos.gpu_broker.card_source import cards_for
    from tinyagentos.gpu_broker.chat_post import ChatImagePoster
    from tinyagentos.gpu_broker.queue_config import load as load_queue_config
    from tinyagentos.gpu_broker.registry import image_engine_names, parse_engine_specs
    from tinyagentos.gpu_broker.placement_service import get_placement_store
    from tinyagentos.gpu_probe import probe_gpus

    server = getattr(app.state.config, "server", None) or {}
    specs = list(parse_engine_specs(server))

    # Also include online worker-hosted records from cluster_services on first use.
    svc_store = getattr(app.state, "cluster_service_store", None)
    if svc_store is not None:
        broker_host = next((s.worker for s in specs if s.worker), None)
        known_names = {s.name for s in specs}
        for rec in await svc_store.list():
            spec = _spec_from_service_record(rec)
            if spec is None or spec.name in known_names:
                continue
            if broker_host is None:
                broker_host = spec.worker
            elif spec.worker and spec.worker != broker_host:
                logger.warning(
                    "cluster service %s on worker %s skipped at broker init: broker is bound to host %s",
                    spec.name, spec.worker, broker_host,
                )
                continue
            specs.append(spec)
            known_names.add(spec.name)

    timings = BrokerTimings(**server.get("gpu_queue_timings", {}))
    cards = cards_for(specs, getattr(app.state, "cluster_manager", None), timings.worker_sample_max_age_s,
                      probe_gpus)
    image_engine = server.get("gpu_image_engine") or next(iter(image_engine_names(specs)), None)
    if not any(s.name == image_engine for s in specs):
        return None
    adapters = await build_adapters(app, specs)
    store = app.state.gpu_queue_store
    placement = await get_placement_store(app)
    poster = ChatImagePoster(data_dir=app.state.data_dir, chat_messages=app.state.chat_messages,
                             chat_channels=app.state.chat_channels, chat_hub=app.state.chat_hub)
    default = next((s.name for s in specs if s.default), None)
    broker = GpuBroker(store=store, placement=placement, adapters=adapters, probe=cards,
                       image_engine=image_engine, default_engine=default, poster=poster, timings=timings)
    await load_queue_config(broker)
    broker.start()
    app.state.gpu_broker = broker
    return broker

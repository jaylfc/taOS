"""Flag, lazy construction and wiring of the broker from ``app.state``."""
from __future__ import annotations

import asyncio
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


def _host_key(host: str | None) -> str | None:
    return host.casefold() if isinstance(host, str) else None


def _warn_state(app_arg, broker) -> dict[str, tuple]:
    owner = getattr(app_arg, "state", None) if app_arg is not None else broker
    state = getattr(owner, "_svc_warn_reasons", None)
    if state is None:
        state = {}
        try:
            setattr(owner, "_svc_warn_reasons", state)
        except Exception:
            pass
    return state


def _warn_once(
    prev: dict[str, tuple],
    seen: dict[str, tuple],
    service_id: str,
    reason: tuple,
    msg: str,
    *args,
) -> None:
    seen[service_id] = reason
    if prev.get(service_id) != reason:
        logger.warning(msg, *args)


def _spec_from_service_record(
    rec: dict,
    *,
    warn_prev: dict[str, tuple] | None = None,
    warn_seen: dict[str, tuple] | None = None,
):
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
        sid = str(rec.get("id") or "")
        reason = ("multi_card", rec.get("host"), len(cards))
        if warn_prev is not None and warn_seen is not None:
            _warn_once(
                warn_prev,
                warn_seen,
                sid,
                reason,
                "cluster service %s on %s spans %d cards; refusing broker adapter until card sets are supported",
                rec.get("id"), rec.get("host"), len(cards),
            )
        else:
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


def _engines_with_running_jobs(broker) -> set[str]:
    """Return engine names currently held by queued/admitting/running jobs on *broker*."""
    engine_use = getattr(broker, "engine_use", None)
    if engine_use:
        return set(engine_use.values())
    return set()


def _broker_host(broker) -> str | None:
    """Fixed host of a broker: its probe card source if set, else its existing adapters ('local' for controller)."""
    probe = getattr(broker, "_probe", None)
    source = getattr(probe, "source", None)
    if source:
        return str(source)
    adapters = getattr(broker, "adapters", None) or {}
    for a in adapters.values():
        w = getattr(getattr(a, "spec", None), "worker", None)
        if w:
            return w
    if adapters:
        return "local"
    return None


def _spec_signature(spec) -> tuple:
    return (
        getattr(spec, "kind", None),
        getattr(spec, "url", None),
        getattr(spec, "ctl_url", None),
        getattr(spec, "gpu", None),
        getattr(spec, "worker", None),
        getattr(spec, "label", None),
    )


def _bind_idle_reconcile(app_arg, broker) -> None:
    if app_arg is None or not hasattr(broker, "_on_engine_idle"):
        return

    async def _reconcile_when_idle() -> None:
        from tinyagentos.cluster.service_registry import reconcile_services_for_app
        await reconcile_services_for_app(app_arg)

    broker._on_engine_idle = _reconcile_when_idle


def _bind_lease_awareness(app_arg, broker) -> None:
    """Let admission see the cluster manager's leases and wake it when one leaves.

    tsk-4orsmy: ``broker.card_lease`` answers "is this card reserved?" and the
    manager's ``_gpu_notify`` wakes waiting jobs the moment a lease is released,
    expires or is forced off. ``cm._gpu_broker`` lets a claim see an ALREADY-BUILT
    queue's card lock (a claim never builds the queue itself). All optional: a
    controller with no cluster manager keeps the old behaviour.
    """
    cm = getattr(getattr(app_arg, "state", None), "cluster_manager", None)
    if cm is None:
        return
    broker.card_lease = cm.lease_for_card_uuid
    cm._gpu_notify = broker.notify_placement_changed
    cm._gpu_broker = broker


async def reconcile_worker_service_adapters(target, records: list[dict], token_lookup=None) -> dict:
    """Add, update or drop worker-service adapters to match cluster service records.

    Accepts either an app (with state.gpu_broker) or a broker-like object.
    Enforces the one-host broker rule (counting 'local' as a host), never
    replaces or drops an adapter while a job is live on it, and retires an
    idle empty broker on app.state so the next get_broker() can bind a new host.
    """
    broker = getattr(getattr(target, "state", None), "gpu_broker", None) or target
    adapters = getattr(broker, "adapters", None)
    if adapters is None:
        return {"added": [], "updated": [], "removed": []}

    app_arg = target if hasattr(target, "state") else None
    _bind_idle_reconcile(app_arg, broker)
    svc_adapters = getattr(broker, "service_adapters", None)
    if svc_adapters is None:
        svc_adapters = set()
        try:
            broker.service_adapters = svc_adapters
        except Exception:
            pass
    retiring = getattr(broker, "retiring", None)
    if retiring is None:
        retiring = set()
        try:
            broker.retiring = retiring
        except Exception:
            pass
    warn_prev = _warn_state(app_arg, broker)
    warn_seen: dict[str, tuple] = {}
    broker_host = _broker_host(broker)

    wanted: dict = {}
    for rec in records:
        spec = _spec_from_service_record(rec, warn_prev=warn_prev, warn_seen=warn_seen)
        if spec is None:
            continue
        if broker_host is None:
            broker_host = spec.worker
        elif _host_key(spec.worker) != _host_key(broker_host):
            _warn_once(
                warn_prev,
                warn_seen,
                spec.name,
                ("other_host", _host_key(spec.worker), _host_key(broker_host)),
                "cluster service %s on worker %s skipped: broker is bound to host %s",
                spec.name, spec.worker, broker_host,
            )
            continue
        wanted[spec.name] = spec

    warn_prev.clear()
    warn_prev.update(warn_seen)

    busy = _engines_with_running_jobs(broker)
    added, updated, removed = [], [], []
    deferred = False

    for name, spec in wanted.items():
        retiring.discard(name)
        cur = adapters.get(name)
        if cur is None:
            built = await build_adapters(app_arg, [spec], token_lookup=token_lookup)
            adapters.update(built)
            svc_adapters.add(name)
            added.append(name)
        elif name not in svc_adapters:
            # Hand-written engine with the same name: never overwrite from service records.
            continue
        elif _spec_signature(getattr(cur, "spec", None)) != _spec_signature(spec):
            if name in busy:
                deferred = True
                continue
            built = await build_adapters(app_arg, [spec], token_lookup=token_lookup)
            adapters.update(built)
            updated.append(name)

    for name in list(adapters.keys()):
        if name in svc_adapters and name not in wanted:
            if name in busy:
                deferred = True
                retiring.add(name)
                continue
            del adapters[name]
            svc_adapters.discard(name)
            retiring.discard(name)
            removed.append(name)

    if deferred and hasattr(broker, "_deferred_reconcile"):
        broker._deferred_reconcile = True

    # Keep broker.image_engine and broker.default_engine pointing at live, non-retiring adapters.
    # Preserve the current image_engine (including queue_config choice) while it is still accepting jobs.
    from tinyagentos.gpu_broker.registry import image_engine_names

    specs_now = [getattr(a, "spec", None) for a in adapters.values() if getattr(a, "spec", None) is not None]
    img_names = [n for n in image_engine_names(specs_now) if n not in retiring]
    server = getattr(getattr(getattr(app_arg, "state", None), "config", None), "server", None) or {}
    cfg_image = server.get("gpu_image_engine")

    if hasattr(broker, "image_engine"):
        if broker.image_engine not in img_names:
            if cfg_image in img_names:
                broker.image_engine = cfg_image
            else:
                broker.image_engine = img_names[0] if img_names else None
            qcfg = getattr(broker, "qcfg", None)
            if qcfg is not None:
                qcfg.gpu_image_engine = broker.image_engine or ""

    if hasattr(broker, "default_engine"):
        if broker.default_engine is not None and (broker.default_engine not in adapters or broker.default_engine in retiring):
            avail = next((n for n in adapters if n not in retiring), None)
            broker.default_engine = img_names[0] if img_names else avail

    in_use = bool(busy) or bool(getattr(broker, "live", None))
    no_image_left = hasattr(broker, "image_engine") and not broker.image_engine
    if (not adapters or no_image_left) and not in_use and app_arg is not None:
        if getattr(app_arg.state, "gpu_broker", None) is broker:
            stop = getattr(broker, "stop", None)
            if callable(stop):
                res = stop()
                if inspect.isawaitable(res):
                    await res
            app_arg.state.gpu_broker = None

    return {"added": added, "updated": updated, "removed": removed}


async def get_broker(app):
    """The app's broker, built on first use from config and online cluster_services.

    Built under the service lock: a worker that goes offline or drains meanwhile is
    handled after the broker is in place, so its adapter is never left behind.
    """
    existing = getattr(app.state, "gpu_broker", None)
    if existing is not None and getattr(app.state, "gpu_renders_resumed", False):
        return existing
    from tinyagentos.cluster.service_registry import _service_lock

    # The lock the service changes take too: no engine list may change while the broker is built.
    async with _service_lock(app):  # building awaits: two callers at once must not build two brokers
        broker = getattr(app.state, "gpu_broker", None) or await _build_broker(app)
        if broker is not None and not getattr(app.state, "gpu_renders_resumed", False):
            await _try_resume_renders(app, broker)
        return broker


async def _try_resume_renders(app, broker) -> None:
    from tinyagentos.gpu_broker import render
    try:
        await render.resume(broker)
        app.state.gpu_renders_resumed = True
    except Exception:  # noqa: BLE001 - image jobs keep working; next lookup retries recovery
        logger.exception("could not resume render jobs; will retry on next broker lookup")


async def _build_broker(app):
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
    # Local hand-written engines (worker=None) count as host "local" so worker records
    # never mix with them.
    svc_store = getattr(app.state, "cluster_service_store", None)
    service_adapter_names: set[str] = set()
    if svc_store is not None:
        warn_prev = _warn_state(app, None)
        warn_seen: dict[str, tuple] = {}
        broker_host = (specs[0].worker or "local") if specs else None
        known_names = {s.name for s in specs}
        for rec in await svc_store.list():
            spec = _spec_from_service_record(rec, warn_prev=warn_prev, warn_seen=warn_seen)
            if spec is None or spec.name in known_names:
                continue
            if broker_host is None:
                broker_host = spec.worker
            elif _host_key(spec.worker) != _host_key(broker_host):
                _warn_once(
                    warn_prev,
                    warn_seen,
                    spec.name,
                    ("other_host", _host_key(spec.worker), _host_key(broker_host)),
                    "cluster service %s on worker %s skipped at broker init: broker is bound to host %s",
                    spec.name, spec.worker, broker_host,
                )
                continue
            specs.append(spec)
            known_names.add(spec.name)
            service_adapter_names.add(spec.name)
        warn_prev.clear()
        warn_prev.update(warn_seen)

    timings = BrokerTimings(**server.get("gpu_queue_timings", {}))
    cards = cards_for(specs, getattr(app.state, "cluster_manager", None), timings.worker_sample_max_age_s,
                      probe_gpus)
    image_names = image_engine_names(specs)
    image_engine = server.get("gpu_image_engine") or next(iter(image_names), None)
    if not any(s.name == image_engine for s in specs):
        return None
    if image_engine not in image_names:  # a control-only engine cannot make pictures: the first that can does
        logger.warning("gpu_image_engine %r makes no images; using %r", image_engine, next(iter(image_names), None))
        if not image_names:
            return None
        image_engine = image_names[0]
    adapters = await build_adapters(app, specs)
    store = app.state.gpu_queue_store
    placement = await get_placement_store(app)
    poster = ChatImagePoster(data_dir=app.state.data_dir, chat_messages=app.state.chat_messages,
                             chat_channels=app.state.chat_channels, chat_hub=app.state.chat_hub)
    default = next((s.name for s in specs if s.default), None)
    broker = GpuBroker(store=store, placement=placement, adapters=adapters, probe=cards,
                       image_engine=image_engine, default_engine=default, poster=poster, timings=timings)
    broker.service_adapters = set(service_adapter_names)
    _bind_idle_reconcile(app, broker)
    _bind_lease_awareness(app, broker)
    await load_queue_config(broker)
    broker.start()
    app.state.gpu_broker = broker
    app.state.gpu_renders_resumed = False
    return broker


async def stop_gpu_broker(app) -> None:
    """Drain render recovery and broker worker/job tasks before closing stores."""
    task = getattr(app.state, "render_resume", None)
    if task is not None and not task.done():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    broker = getattr(app.state, "gpu_broker", None)
    if broker is not None:
        await broker.stop()


async def resume_renders(app) -> None:
    """At start-up: a render cut off by a restart continues without waiting for a first request."""
    try:
        if queue_enabled() and await app.state.gpu_queue_store.unfinished("render"):
            await get_broker(app)
    except Exception:  # noqa: BLE001 - a queue that cannot start must not stop the controller
        logger.exception("could not resume render jobs")

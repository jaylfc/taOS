"""Flag, lazy construction and wiring of the broker from ``app.state``."""
from __future__ import annotations

import asyncio
import logging

from tinyagentos.gpu_queue_flag import gpu_queue_mode

logger = logging.getLogger(__name__)


def queue_enabled() -> bool:
    return gpu_queue_mode() == "on"


async def get_broker(app):
    """The app's broker, built on first use from config. None when engines are not configured."""
    existing = getattr(app.state, "gpu_broker", None)
    if existing is not None:
        if not getattr(app.state, "gpu_renders_resumed", False):
            await _try_resume_renders(app, existing)
        return existing
    lock = getattr(app.state, "gpu_broker_lock", None)
    if lock is None:  # no await between the read and the write, so there is only ever one lock
        lock = app.state.gpu_broker_lock = asyncio.Lock()
    async with lock:  # building awaits: two callers at once must not build two brokers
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

    async def token(secret: str | None, used_for: str) -> str:
        sec = await app.state.secrets.get(secret, source="gpu-broker") if secret else None
        if not sec:
            raise RuntimeError(f"secret {secret!r} for {used_for} is not set")
        return sec["value"]

    adapters = {s.name: await ENGINE_KINDS[s.kind].build(s, token) for s in specs}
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

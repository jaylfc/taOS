"""``GET /api/gpu/stream``: one SSE connection carries everything the taOStask app draws.

Frames (``event:`` name, JSON object ``data:``):

- ``devices`` {"devices": [...], "probe_available": bool}: on connect, after
  queue events (at most every ``DEVICES_MIN_S``) and with each keepalive;
- ``event``: a queue-event row {id, job_id, ts, state, detail, vram}, ``id:`` set;
- ``job`` {"job": {...}}: the job an event touched, and every waiting job when
  the line is reordered (bump, a job starting);
- ``config``: the queue settings after a change.

A person sees only their own jobs' events; an admin sees all. The app
synthesises a job row from any event it receives, so filtering is also what
keeps other people's work off their screen.
"""
from __future__ import annotations

import asyncio
import json
import time

from tinyagentos.gpu_broker import queue_config
from tinyagentos.gpu_broker.api_views import devices_view, job_view
from tinyagentos.gpu_broker.queue_view import config, placed

KEEPALIVE_S = 10.0
DEVICES_MIN_S = 2.0


def frame(name: str, data: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {name}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def _visible(job: dict | None, user) -> bool:
    return job is not None and (user.is_admin or job.get("user_id") == user.user_id)


async def _job_frames(broker, user, only: str | None = None):
    """``job`` frames for waiting jobs this viewer may see (all of them, or just *only*)."""
    order = await placed(broker)
    by_id = {j["id"]: p for j, p in order}
    if only is not None:
        job = await broker.store.get_job(only)
        if _visible(job, user):
            yield frame("job", {"job": job_view(job, viewer=user.user_id, placed=by_id.get(only))})
        return
    for job, p in order:
        if _visible(job, user):
            yield frame("job", {"job": job_view(job, viewer=user.user_id, placed=p)})


async def frames(request, broker, user):
    q = broker.hub.subscribe()  # subscribed inside the generator so a never-started stream leaks nothing
    try:
        yield frame("devices", await devices_view(broker))
        last_devices = time.monotonic()
        while True:
            try:
                kind, payload = await asyncio.wait_for(q.get(), timeout=KEEPALIVE_S)
            except asyncio.TimeoutError:
                if await request.is_disconnected():
                    return
                yield ": keepalive\n\n"
                yield frame("devices", await devices_view(broker))
                last_devices = time.monotonic()
                continue
            if kind == "event":
                job_id = payload["job_id"]
                if job_id:
                    if not _visible(await broker.store.get_job(job_id), user):
                        continue
                    # the job first: the app builds a blank row for an unknown job id, and the
                    # "asked for an image" line needs the requester the job frame carries
                    async for f in _job_frames(broker, user, only=job_id):
                        yield f
                    yield frame("event", payload, payload["id"])
                else:
                    yield frame("event", payload, payload["id"])
                if payload["state"] == "config_changed":
                    yield frame("config", queue_config.view(broker, await config(broker)))
                if time.monotonic() - last_devices >= DEVICES_MIN_S:
                    yield frame("devices", await devices_view(broker))
                    last_devices = time.monotonic()
            elif kind == "reordered":
                async for f in _job_frames(broker, user):
                    yield f
    finally:
        broker.hub.unsubscribe(q)

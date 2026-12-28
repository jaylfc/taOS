"""Render jobs: frames from a scene file, in turns, on whichever engine renders.

Room is made and given back by the broker's own steps (``_make_room``,
``_give_back``); this module only adds what a long job needs. Frames are kept
under ``<results>/render/<job>/frames``, so what is on disk is what is done:
a turn, or a controller that restarted, continues at the first missing frame.

A turn lasts at most ``render_turn_s``. The engine is told that same time and
stops by itself, so it has stopped before the hold on an unloaded engine can
run out, also when the controller is gone. After a turn the card is given back
only when somebody waits for it.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import uuid
from pathlib import Path

from tinyagentos.atomic_io import durable_replace
from tinyagentos.gpu_broker.admission import Cancelled, admit
from tinyagentos.gpu_broker.broker import JobError
from tinyagentos.gpu_broker.engine_kinds import runs_renders
from tinyagentos.gpu_broker.errors import EngineError
from tinyagentos.gpu_broker.lifecycle import SwapState
from tinyagentos.gpu_broker.placement_resolve import PlacementRefused
from tinyagentos.gpu_broker.queue_view import config

logger = logging.getLogger(__name__)

MAX_PIXEL_BYTES = 32  # twice a 32-bit float RGBA picture: more than any frame of that size is
NO_CARD = "none"  # an engine with gpu: none renders on the processor and nothing is unloaded for it


class _CancelAsked(Exception):
    """Somebody cancelled the job while it ran."""


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]


def job_dir(broker, job_id: str) -> Path:
    return broker.results_dir / "render" / job_id


def scene_path(broker, job_id: str) -> Path:
    return job_dir(broker, job_id) / "scene.blend"


def frames_dir(broker, job_id: str) -> Path:
    return job_dir(broker, job_id) / "frames"


def frame_name(number: int, fmt: str) -> str:
    return f"frame_{number:04d}.{fmt}"


def write_frame(path: Path, block: bytes) -> None:
    with open(path, "ab") as out:
        out.write(block)


async def fetch_frame(engine, job_id: str, number: int, path: Path, limit: int, *, check=None) -> None:
    """Whole or not at all: a half-written frame must never count as done. Written as it arrives."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.unlink(missing_ok=True)  # this job's own unfinished file
    try:
        async for block in engine.frame(job_id, number, limit):
            if check is not None:
                await check()
            await asyncio.to_thread(write_frame, part, block)
        if check is not None:
            await check()
        await asyncio.to_thread(durable_replace, part, path)
    finally:
        part.unlink(missing_ok=True)


def renderers(broker) -> list[str]:
    return [name for name, a in broker.adapters.items() if runs_renders(a.spec.kind)]


def done_frames(broker, job: dict) -> list[int]:
    s, where = job["settings"], frames_dir(broker, job["id"])
    if not where.is_dir():
        return []
    first, last, fmt = s["first"], s["last"], s["format"]
    pat = re.compile(rf"^frame_([0-9]{{4,7}})\.{re.escape(fmt)}$")
    found = []
    with os.scandir(where) as entries:
        for entry in entries:
            m = pat.match(entry.name)
            if m and entry.is_file(follow_symlinks=False):
                n = int(m.group(1))
                if first <= n <= last:
                    found.append(n)
    return sorted(found)


def total_frames(job: dict) -> int:
    return job["settings"]["last"] - job["settings"]["first"] + 1


def _active_renders(broker) -> set[str]:
    active = getattr(broker, "_active_renders", None)
    if active is None:
        active = set()
        broker._active_renders = active
    return active


async def submit(broker, *, job_id: str, settings: dict, agent: str | None, user_id: str | None, band: int,
                 app: str | None = None) -> str:
    """Queue a render whose scene is already at ``scene_path(broker, job_id)``."""
    engine = renderers(broker)[0]
    await broker.store.create_job(job_id=job_id, kind="render", settings=settings, prompt="", size="",
                                  chat_ref=None, agent=agent, user_id=user_id, engine=engine, app=app, band=band)
    await broker._event(job_id, "queued", {"engine": engine, "band": band,
                                           "frames": settings["last"] - settings["first"] + 1})
    _active_renders(broker).add(job_id)
    broker.live.add(job_id)
    broker._queue.put_nowait(job_id)
    return job_id


async def resume(broker) -> int:
    """Queue again the renders a restart cut off. Returns how many."""
    active = _active_renders(broker)
    count = 0
    for job in await broker.store.unfinished("render"):
        if job["id"] in active:
            continue
        if job["cancel_requested"]:
            await _cancelled(broker, job["id"])
            continue
        await broker.store.update_job(job["id"], status="queued")
        await broker._event(job["id"], "queued", {"engine": job["engine"], "resumed": True})
        active.add(job["id"])
        broker.live.add(job["id"])
        broker._queue.put_nowait(job["id"])
        count += 1
    return count


async def run(broker, job_id: str) -> None:
    """One render from queued to its end. Records its own failures."""
    engine = None
    try:
        while True:
            job = await broker.store.get_job(job_id)
            if job["status"] == "cancelled":
                return
            if job["cancel_requested"]:
                raise _CancelAsked
            engine = broker.adapters.get(job["engine"] or "")
            if engine is None or not runs_renders(engine.spec.kind):
                raise JobError(f"the render engine {job['engine']} is no longer configured")
            if len(done_frames(broker, job)) == total_frames(job):
                await _reload_held_by(broker, job_id, engine)
                break
            waiting = await _on_the_card(broker, job, engine)
            if not waiting:
                break
            await _let_them_go_first(broker, job_id, waiting)
        await _finish(broker, job_id)
    except Cancelled:
        return
    except _CancelAsked:
        await _cancelled(broker, job_id)
    except (JobError, EngineError, PlacementRefused, OSError) as exc:
        await _failed(broker, job_id, str(exc))
    except Exception as exc:  # noqa: BLE001 - recorded on the job, never swallowed
        logger.exception("render job %s failed", job_id)
        await _failed(broker, job_id, f"{type(exc).__name__}: {exc}")
    finally:
        _active_renders(broker).discard(job_id)
        broker.live.discard(job_id)
        broker.ledger.wanting.pop(job_id, None)
        broker.ledger.aging.pop(job_id, None)
    if engine is not None and (await broker.store.get_job(job_id))["status"] in ("done", "failed", "cancelled"):
        try:
            await engine.discard(job_id)
        except EngineError as exc:
            logger.warning("render job %s: the engine kept its working copy: %s", job_id, exc)


async def _on_the_card(broker, job: dict, engine) -> set[str] | None:
    """Take a card (or the processor), render turns on it, give it back. Returns who it gave way to."""
    job_id, dev, blockers = job["id"], None, []
    if engine.spec.gpu == NO_CARD:
        # it wants no card: said before it waits, or everybody ranked behind it would wait for it to look
        broker.ledger.wanting[job_id] = []
        broker.notify_placement_changed()
        lock = broker.lock_for(f"processor:{engine.name}")
        await lock.acquire()
        if not await broker.store.claim_job(job_id):
            lock.release()
            raise Cancelled
    else:
        broker.live.add(job_id)
        try:
            dev, blockers, _model = await admit(broker, job, engine, None)  # returns with the card locked
        finally:
            broker.live.discard(job_id)
            broker.ledger.wanting.pop(job_id, None)
            broker.ledger.aging.pop(job_id, None)
            broker.hub.publish("reordered")
        lock = broker.lock_for(dev.uuid)
        broker.ledger.hold(dev.uuid, job_id)
        broker.notify_placement_changed()
    unloaded: list = []
    renewers: dict = {}
    sw = SwapState()
    try:
        await broker.store.update_job(job_id, device=dev.uuid if dev else None,
                                      started_at=job["started_at"] or time.time())
        return await _turns(broker, job_id, engine, dev, blockers, unloaded, renewers, sw)
    finally:
        try:
            stop_confirmed = True
            try:
                await engine.stop()
            except EngineError as exc:  # it stops by itself at its end time
                stop_confirmed = False
                await broker._event(job_id, "engine_stop_failed", {"engine": engine.name, "error": str(exc)})
            if stop_confirmed:
                note = await broker._give_back(job_id, engine, unloaded, renewers, sw)
            else:
                for t in renewers.values():
                    t.cancel()
                note = f"{engine.name} stop was not confirmed; skipping resident reload until engine hold expires"
            if note:
                await broker.store.update_job(job_id, error=note)
        finally:
            if dev is not None:
                broker.ledger.release(dev.uuid, job_id)
            lock.release()
            broker.notify_placement_changed()


async def _turns(broker, job_id: str, engine, dev, blockers, unloaded, renewers, sw) -> set[str] | None:
    made_room = False
    # read once: the hold on an unloaded engine is sized with it, so no turn on this card may be longer
    turn_s = (await config(broker)).render_turn_s
    while True:
        job = await broker.store.get_job(job_id)
        s, done = dict(job["settings"]), set(done_frames(broker, job))
        if len(done) == total_frames(job):
            return None
        left = s["max_run_s"] - s.get("ran_s", 0.0)
        if left <= 0:
            raise JobError(_over_time(s))
        per_frame = s.get("first_frame_s")
        eta = min(turn_s, (total_frames(job) - len(done)) * per_frame) if per_frame else turn_s
        if not made_room and dev is not None:
            est = await engine.estimate(job)
            need = await engine.memory_needed(job)
            broker.ledger.reserve(dev.uuid, need)
            await broker._make_room(job_id, "render job", dev, blockers, need,
                                    int(est.load_s + turn_s + broker.t.hold_margin_s), est.load_s + eta,
                                    unloaded, renewers, sw)
            broker.ledger.unreserve(dev.uuid)
        made_room = True
        _asked_to_stop(await broker.store.get_job(job_id))
        if (await engine.job_state(job_id))["state"] == "new":
            await engine.send_scene(job_id, scene_path(broker, job_id))
        stop_after = min(turn_s, left)
        assigned_device = "cpu" if dev is None else (
            f"amd:{dev.index}" if dev.uuid.startswith("amd-") else f"nvidia:{dev.uuid}"
        )
        await engine.start(job_id, {**{k: s[k] for k in ("first", "last", "width", "height", "samples", "format")},
                                    "skip": sorted(done), "stop_after_s": stop_after, "device": assigned_device})
        await broker._status(job_id, "running")
        await broker._event(job_id, "running", {"engine": engine.name, "frames_left": total_frames(job) - len(done),
                                                "eta_s": round(eta)})
        new, state = await _follow(broker, job_id, engine, s, done)
        if state["state"] == "failed":
            raise JobError(state.get("error") or "the render failed")
        if len(done) == total_frames(job):
            return None
        if state["state"] == "done":
            raise JobError("the engine ended without writing every frame")
        if stop_after < turn_s:
            raise JobError(_over_time(s))
        if not new:
            raise JobError(f"one frame takes longer than a turn of {turn_s} s; raise render_turn_s")
        waiting = await _waiting_for(broker, job_id, engine, dev)
        if waiting:
            await broker._event(job_id, "yielded", {"frames_done": len(done), "waiting": len(waiting)})
            return waiting


async def _follow(broker, job_id: str, engine, s: dict, done: set[int]) -> tuple[int, dict]:
    """Poll one turn: fetch each finished frame, obey cancel and the longest run time.

    An engine that gives no answer at all is asked again for ``engine_silent_s``;
    an answer with an error status fails the job at once.
    """
    loop = asyncio.get_running_loop()
    begun, ran_before, done_before = loop.time(), s.get("ran_s", 0.0), len(done)
    run_deadline = begun + max(0.0, s["max_run_s"] - ran_before)
    silent_since = None
    try:
        while True:
            await asyncio.sleep(broker.t.poll_s)
            _asked_to_stop(await broker.store.get_job(job_id))
            over = loop.time() >= run_deadline
            try:
                state = await engine.job_state(job_id)
                await _take_frames(broker, job_id, engine, s, done, state, run_deadline=run_deadline)
            except EngineError as exc:
                if over:
                    raise JobError(_over_time(s)) from exc
                if exc.status is not None:
                    raise
                if silent_since is None:
                    silent_since = loop.time()
                    await broker._event(job_id, "engine_silent", {"engine": engine.name, "error": str(exc)})
                if loop.time() - silent_since >= broker.t.engine_silent_s:
                    raise
                continue
            silent_since = None
            if state.get("first_frame_s") and not s.get("first_frame_s"):
                s["first_frame_s"] = state["first_frame_s"]
            if state["state"] in ("new", "ready"):  # it was started, and the engine no longer knows that
                raise JobError(f"{engine.name} lost the render (was it restarted?)")
            if state["state"] != "running":
                return len(done) - done_before, state
            if over:
                raise JobError(_over_time(s))
    finally:
        s["ran_s"] = ran_before + loop.time() - begun
        await broker.store.update_job(job_id, settings=s)


async def _take_frames(broker, job_id: str, engine, s: dict, done: set[int], state: dict,
                       *, run_deadline: float | None = None) -> int:
    """Fetch the finished frames not yet here. Returns how many."""
    new, total = 0, s["last"] - s["first"] + 1
    loop = asyncio.get_running_loop()

    async def _check_during_download() -> None:
        _asked_to_stop(await broker.store.get_job(job_id))
        if run_deadline is not None and loop.time() >= run_deadline:
            raise JobError(_over_time(s))

    for number in state.get("frames") or []:
        if number in done or not s["first"] <= number <= s["last"]:
            continue
        await _check_during_download()
        await fetch_frame(engine, job_id, number, frames_dir(broker, job_id) / frame_name(number, s["format"]),
                          s["width"] * s["height"] * MAX_PIXEL_BYTES + 1024 * 1024,
                          check=_check_during_download)
        done.add(number)
        new += 1
        await broker._event(job_id, "frame", {"frame": number, "done": len(done), "total": total})
    return new


def _asked_to_stop(job: dict) -> None:
    if job["cancel_requested"]:
        raise _CancelAsked


def _over_time(s: dict) -> str:
    return f"stopped: over its longest run time of {s['max_run_s']:g} s"


async def _waiting_for(broker, job_id: str, engine, dev) -> set[str]:
    """The waiting jobs that could use what this one holds."""
    out = set()
    for job in await broker.store.waiting_jobs():
        if job["id"] == job_id or job["id"] not in broker.live:
            continue
        cards = broker.ledger.wanting.get(job["id"])
        if (job["engine"] == engine.name) if dev is None else (cards is None or dev.uuid in cards):
            out.add(job["id"])
    return out


async def _let_them_go_first(broker, job_id: str, waiting: set[str]) -> None:
    """Back in the line, holding nobody back, until those that waited have started."""
    await broker.store.update_job(job_id, status="queued", device=None)
    while True:
        woke = broker.wake_event()
        job = await broker.store.get_job(job_id)
        if job["status"] == "cancelled":
            return
        _asked_to_stop(job)
        still = {j["id"] for j in await broker.store.waiting_jobs()} & waiting & broker.live
        if not still:
            return
        try:
            await asyncio.wait_for(woke.wait(), timeout=broker.t.blocked_poll_s)
        except asyncio.TimeoutError:
            pass


async def _reload_held_by(broker, job_id: str, engine) -> None:
    """Reload any resident engines still held by *job_id* after a restart recovery."""
    held = []
    for name, adapter in broker.adapters.items():
        if name == engine.name or not hasattr(adapter, "load"):
            continue
        try:
            st = await adapter.status()
        except Exception as exc:  # noqa: BLE001 - one unreachable engine must not block reloading others
            logger.warning("render recovery %s: status check failed for %s: %s", job_id, name, exc)
            continue
        if st.get("state") == "unloaded" and st.get("holder") == job_id:
            held.append(adapter)
    if not held:
        return
    # After a controller restart the adapter has no in-memory job_id: check real ctl state and stop first.
    try:
        st = await engine.job_state(job_id)
        if st.get("state") == "running":
            engine.job_id = job_id
            await engine.stop()
    except Exception as exc:  # noqa: BLE001 - do not reload resident engines while Blender may still run
        logger.warning("render recovery %s: could not confirm %s stopped before reload: %s", job_id, engine.name, exc)
        return
    note = await broker._give_back(job_id, engine, held, {}, SwapState())
    if note:
        await broker.store.update_job(job_id, error=note)


async def _finish(broker, job_id: str) -> None:
    where = str(frames_dir(broker, job_id))
    finished = await broker.store.finish_render_job(job_id, where, time.time())
    if not finished:
        await _cancelled(broker, job_id)
        return
    await broker._event(job_id, "done", {"result_path": where})


async def _cancelled(broker, job_id: str) -> None:
    await broker.store.update_job(job_id, status="cancelled", finished_at=time.time())
    await broker._event(job_id, "cancelled", {})
    broker.notify_placement_changed()


async def _failed(broker, job_id: str, error: str) -> None:
    before = (await broker.store.get_job(job_id)).get("error")  # a note from giving the card back
    await broker._fail(job_id, f"{error}; {before}" if before else error)

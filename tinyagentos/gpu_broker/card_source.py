"""Where the GPU broker reads its cards: this host's probe, or a cluster worker's report.

tsk-57ooag. A controller with no graphics card (an ARM board) whose engines run
on a paired cluster worker cannot measure those cards itself: engines configured
with ``worker: <name>`` make the broker read that worker's per-card heartbeat
rows (tsk-3whzhd, ``tinyagentos/cluster/gpu_devices.py``) instead. Engines with
no ``worker`` keep this host's nvidia-smi probe, unchanged.

Every reading carries its source (``local`` or the worker name) and the time it
was sampled, on the controller's clock. A worker sample older than
``BrokerTimings.worker_sample_max_age_s`` reads as unknown with a reason that
names the worker and the age: never as 0 MiB used, never as the last value.
Wait loops pass the time of the action they wait for, so a sample taken before
it cannot end the wait.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from tinyagentos.cluster.gpu_devices import device_views
from tinyagentos.gpu_broker.registry import EngineConfigError
from tinyagentos.gpu_probe import GpuDevice

LOCAL = "local"
LOCAL_UNAVAILABLE = "GPU probe unavailable: cannot confirm free VRAM"


@dataclass(frozen=True)
class CardReading:
    devices: list[GpuDevice] | None   # None = unknown (see reason)
    sampled_at: float | None          # controller clock
    source: str                       # "local" or the worker name
    reason: str | None = None         # why devices is None (may carry an age that changes)
    fatal: bool = False               # waiting will not fix it
    kind: str = ""                    # stable name of the reason, e.g. "stale"; the age is not in it

    @property
    def wait_key(self) -> str:
        """Same while the cause is the same, so a waiting job records it once, not every poll."""
        return f"{self.source}:{self.kind}"


class LocalCards:
    """This host's probe (the behaviour before worker engines existed)."""

    source = LOCAL

    def __init__(self, probe):
        self._probe = probe

    def read(self) -> CardReading:
        devs = self._probe() or None
        return CardReading(devs, time.time(), LOCAL, None if devs else LOCAL_UNAVAILABLE, fatal=not devs)

    def __call__(self):
        return self.read().devices


def _find_worker(cluster, name: str):
    """The registered worker *name* names, its case ignored (as cards_for compares them)."""
    get = getattr(cluster, "get_worker", None)
    worker = get(name) if get is not None else None
    if worker is not None:
        return worker
    wanted = (name or "").strip().casefold()
    for candidate in (getattr(cluster, "get_workers", lambda: [])() or []):
        if (getattr(candidate, "name", "") or "").casefold() == wanted:
            return candidate
    return None


class WorkerCards:
    """The cards a cluster worker reported in its last heartbeat."""

    def __init__(self, cluster, worker: str, max_age_s: float):
        self._cluster, self.source, self._max_age_s = cluster, worker, max_age_s

    def read(self) -> CardReading:
        src = self.source
        worker = _find_worker(self._cluster, src)
        if worker is None:
            return CardReading(None, None, src, f"worker {src} is not a registered cluster worker",
                               fatal=True, kind="unknown-worker")
        views = device_views(worker, max_age_s=self._max_age_s)
        if views is None:
            return CardReading(None, None, src, f"worker {src} has not reported its cards yet", kind="unreported")
        if not views[0]["fresh"]:
            age = views[0]["age_s"]
            when = f"for {int(age)} s" if age is not None else "yet"
            return CardReading(None, None, src, f"worker {src} has not reported its cards {when}", kind="stale")
        measured = [v for v in views if v["used_mb"] is not None and v.get("total_mb")]
        # A leasable card the worker cannot measure makes the reading unknown (the job
        # waits): dropping it would let placement refuse a job pinned to it for good.
        # A card with no lease class (an iGPU, say) is simply left out.
        leasable = set(getattr(worker, "resources", None) or [])
        blind = [v["id"] for v in views if v not in measured and v["id"] in leasable]
        if blind or not measured:
            what = f"card {', '.join(blind)}" if blind else "any of its cards"
            return CardReading(None, None, src, f"worker {src} cannot measure {what}", kind="unmeasured")
        devs = [
            GpuDevice(uuid=v.get("uuid") or v["id"], index=int(v.get("index", 0)), name=v.get("name") or v["id"],
                      total_mb=int(v["total_mb"]), used_mb=int(v["used_mb"]))
            for v in measured
        ]
        return CardReading(devs, worker.gpu_devices_sampled_at, src)

    def __call__(self):
        return self.read().devices


def host_label(worker: str | None) -> str:
    return f"worker {worker}" if worker and worker != LOCAL else "this controller"


def cards_for(specs, cluster, max_age_s: float, local_probe):
    """The card source for a broker's engines. All of them must be on one host."""
    hosts = sorted({(s.worker or "").casefold() for s in specs})
    if len(hosts) > 1:
        raise EngineConfigError(
            "all GPU engines of the queue must run on one host, but they are configured on "
            + " and ".join(host_label(h or None) for h in hosts))
    host = next((s.worker for s in specs if s.worker), "")  # the name as configured
    return WorkerCards(cluster, host, max_age_s) if host else LocalCards(local_probe)


async def read_cards(broker) -> CardReading:
    """The broker's cards now. A bare probe function reads as this host's."""
    probe = broker._probe
    if hasattr(probe, "read"):
        return await asyncio.to_thread(probe.read)
    devs = await asyncio.to_thread(probe) or None
    return CardReading(devs, time.time(), LOCAL, None if devs else LOCAL_UNAVAILABLE, fatal=not devs)


async def unknown_reason(broker, since: float | None = None) -> str | None:
    """Why the broker has no usable reading of its cards (taken after *since*), or None.

    Used to say why a wait ran out: "worker <name> has not reported its cards
    for <n> s" rather than a card that merely "did not free" in time.
    """
    reading = await read_cards(broker)
    if reading.devices is None:
        return reading.reason
    if since is not None and (reading.sampled_at is None or reading.sampled_at < since):
        if reading.sampled_at is None:
            return f"{host_label(reading.source)} gave no dated reading of its cards"
        return (f"{host_label(reading.source)} has not reported its cards "
                f"for {int(time.time() - reading.sampled_at)} s")
    return None


async def read_card(broker, dev_uuid: str, since: float | None = None) -> GpuDevice | None:
    """One card, or None when unknown or (with *since*) sampled before that time."""
    reading = await read_cards(broker)
    if reading.devices is None:
        return None
    if since is not None and (reading.sampled_at is None or reading.sampled_at < since):
        return None
    return next((d for d in reading.devices if d.uuid == dev_uuid), None)

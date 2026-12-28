"""
Atomic VRAM reservation — check-and-reserve to prevent TOCTOU races.

When two concurrent model loads both check available VRAM before either
consumes it, they can both pass and cause OOM.  This module provides
atomic check-and-reserve semantics: check available VRAM, reserve what
you need, then load the model.  Concurrent callers see the reserved
capacity and back off.

The ledger reserves PER DEVICE: every reservation carries the UUID of the
card it was admitted on, and one card's reservations never reduce another
card's free memory. ``reserve()`` without a device picks the first card (by
index) with enough effective free memory.

Pattern:

    mgr = VramReservationManager()
    reservation = await mgr.reserve(vram_mb=4096, caller="ollama-pull")
    if reservation is not None:
        try:
            await load_model()
        finally:
            mgr.release(reservation.reservation_id)
    else:
        raise RuntimeError("Not enough VRAM")

The reservation is *not* a context manager — callers must release
explicitly (typically in a ``finally`` block) so the reservation can
outlive a single ``async with`` block while the model loads.

NVIDIA cards are read through nvidia-smi, AMD cards of 6 GiB or more through
sysfs. On any other host (Apple/Rockchip, a graphics part inside the
processor), or when the figures cannot be read, the probe returns ``None``
and :meth:`reserve` fails OPEN with bookkeeping only, matching
cluster ``claim_lease`` when ``free_vram_mb is None``. Stale reservations
(hung installers that never call :meth:`release`) are reclaimed by a TTL
sweep so later pulls are not stuck at 503 until controller restart.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from tinyagentos.gpu_probe import (
    GpuDevice,
    aggregate_free_total,
    probe_local_gpus,
    synthetic_device,
)

if TYPE_CHECKING:
    from typing import Callable
logger = logging.getLogger(__name__)

# Default TTL for a reservation held by a hung installer. Model pulls can
# take a while on slow links; 1h is generous for normal installs but still
# reclaims stuck capacity so later pulls are not permanently denied.
DEFAULT_RESERVATION_TTL_SECONDS = 3600.0


@dataclass
class VramReservation:
    """A held VRAM reservation.  Release via manager.release()."""

    reservation_id: str
    vram_mb: int
    caller: str
    created_at: float
    # UUID of the card holding the reservation; None when the host has no
    # probe (bookkeeping only).
    device_id: str | None = None


class VramReservationManager:
    """Atomic VRAM check-and-reserve for model loads.

    Thread-safe via ``asyncio.Lock``.  Reads real-time VRAM from
    the cards and subtracts in-flight reservations so concurrent
    callers see the capacity already promised to others.

    Zero-VRAM reservations (``vram_mb <= 0``) always succeed as a
    lightweight marker — no lock acquisition, no probe, no accounting.

    Reservations older than ``ttl_seconds`` are reclaimed on the next
    :meth:`reserve` / :meth:`sweep_stale` / accessor call so a crashed
    installer cannot hold capacity forever.
    """

    def __init__(
        self,
        ttl_seconds: float = DEFAULT_RESERVATION_TTL_SECONDS,
        probe: "Callable[[], tuple[int, int] | None] | None" = None,
    ) -> None:
        self._lock = asyncio.Lock()
        # threading.Lock guarding ALL three _pending / _reserved_vram_mb
        # mutators — the sweep, release(), and the commit write in reserve() —
        # so a sweep iterating _pending (dispatched via asyncio.to_thread from
        # available_vram()/stats()) cannot race a concurrent release/reserve
        # from another thread (M3).  The asyncio lock serializes the
        # reserve check→probe→commit path; this thread-lock serializes the
        # sweep + release + commit against each other so dict-changed-during-
        # iteration and lost updates cannot corrupt state.
        self._thread_lock = threading.Lock()
        self._reserved_vram_mb: int = 0
        # Reserved MiB per device UUID (reservations with no device are only
        # counted in the total).
        self._reserved_by_device: dict[str, int] = {}
        self._pending: dict[str, VramReservation] = {}
        self._ttl_seconds = float(ttl_seconds)
        # An injectable probe overrides the real one (used by the GPU arbiter to
        # share one ledger with a test-supplied probe, taOS #185/#894). It must
        # return ``(free_mb, total_mb)`` or ``None`` when VRAM cannot be read.
        self._probe_override = probe

    # ── public API ──────────────────────────────────────────────────

    async def reserve(
        self,
        vram_mb: int,
        caller: str = "",
        device_id: str | None = None,
    ) -> VramReservation | None:
        """Atomically check available VRAM and reserve *vram_mb* MiB.

        With *device_id* (a GPU UUID) only that card is considered; an unknown
        UUID is refused. Without it the first card with room is used.

        Returns a ``VramReservation`` if admitted, ``None`` if
        insufficient VRAM.  Caller **must** call :meth:`release` when
        done — this object is not a context manager so the reservation
        can outlive a single ``async with`` block while the model loads.

        *vram_mb* ≤ 0 always succeeds without probing VRAM or acquiring
        the lock (a lightweight no-op marker).

        When no hardware probe is available the call fails OPEN: the
        reservation is recorded for bookkeeping but never refused, matching
        cluster ``claim_lease`` when free VRAM is unknown.
        """
        if vram_mb <= 0:
            return VramReservation(
                reservation_id=f"vr_{secrets.token_hex(4)}",
                vram_mb=0,
                caller=caller or "noop",
                created_at=time.time(),
            )

        async with self._lock:
            # Drop hung installers before admission so stale holds cannot
            # permanently starve later pulls.
            self._sweep_stale_locked()

            # Probe in a thread: nvidia-smi is a blocking subprocess and this
            # runs on a request hot path while holding the lock.
            devices = await asyncio.to_thread(self._probe_devices)
            chosen: str | None = None
            if devices is None:
                # No VRAM figures on this hardware (Apple/Rockchip, a small
                # AMD part) or a failed nvidia-smi. Fail OPEN, matching the
                # cluster lease ledger (manager.claim_lease): we cannot prove
                # insufficiency, so admit and keep bookkeeping only. A closed
                # fail here would 503 every model pull on such hosts.
                effective_free = vram_mb  # unknown; grant-log then shows 0
                logger.info(
                    "vram-reservation: no VRAM probe available; admitting %d "
                    "MiB for %r unenforced (bookkeeping only)", vram_mb, caller,
                )
            else:
                chosen, effective_free = self._pick_device(devices, vram_mb, device_id)
                if chosen is None:
                    logger.debug(
                        "vram-reservation: denied, need %d MiB on %s, best "
                        "effective free %d MiB",
                        vram_mb, device_id or "any card", effective_free,
                    )
                    return None

            reservation_id = f"vr_{secrets.token_hex(4)}"
            reservation = VramReservation(
                reservation_id=reservation_id,
                vram_mb=vram_mb,
                caller=caller,
                created_at=time.time(),
                device_id=chosen,
            )
            # Guard the commit against the sweep (M3): a sweep running in a
            # to_thread worker iterates _pending, so this write must take the
            # same thread-lock release()/sweep use or it can race them.
            with self._thread_lock:
                self._reserved_vram_mb += vram_mb
                self._add_device_reserved(chosen, vram_mb)
                self._pending[reservation_id] = reservation

            logger.info(
                "vram-reservation: granted %d MiB to %r (id=%s, "
                "total reserved=%d MiB, effective free=%d MiB)",
                vram_mb, caller, reservation_id,
                self._reserved_vram_mb, effective_free - vram_mb,
            )
            return reservation

    def release(self, reservation_id: str) -> bool:
        """Release a reservation.  Idempotent — safe to call repeatedly.

        Returns ``True`` if a reservation was actually released,
        ``False`` if *reservation_id* was unknown or already released.
        """
        with self._thread_lock:
            reservation = self._pending.pop(reservation_id, None)
            if reservation is not None:
                self._reserved_vram_mb -= reservation.vram_mb
                self._add_device_reserved(reservation.device_id, -reservation.vram_mb)
                logger.debug(
                    "vram-reservation: released %d MiB for %r (id=%s, "
                    "total reserved=%d MiB)",
                    reservation.vram_mb, reservation.caller,
                    reservation_id, self._reserved_vram_mb,
                )
                return True
        return False

    def sweep_stale(self, now: float | None = None) -> int:
        """Reclaim reservations older than the configured TTL.

        Returns the number of reservations reclaimed. Called automatically
        from :meth:`reserve` and the sync accessors; exposed for tests and
        optional background sweeps.
        """
        return self._sweep_stale_locked(now=now)

    # ── read-only accessors ─────────────────────────────────────────

    @property
    def reserved_vram_mb(self) -> int:
        """Total VRAM currently reserved (MiB)."""
        return self._reserved_vram_mb

    @property
    def pending_count(self) -> int:
        """Number of active reservations."""
        return len(self._pending)

    @property
    def ttl_seconds(self) -> float:
        """Configured reservation TTL in seconds (0 disables expiry)."""
        return self._ttl_seconds

    def available_vram(self) -> tuple[int, int]:
        """Return ``(effective_free_mb, total_mb)`` of the card with the most
        room, after subtracting in-flight reservations on that card.

        This is the largest block a single allocation can get. Use
        :meth:`available_by_device` for every card.

        When no probe is available, returns ``(0, 0)``; callers on that
        path should already have been admitted fail-open by :meth:`reserve`
        (a deny message never reports these zeros as real capacity).
        """
        by_device = self.available_by_device()
        if not by_device:
            return 0, 0
        return max(by_device.values(), key=lambda pair: pair[0])

    def available_by_device(self) -> dict[str, tuple[int, int]]:
        """Return ``{gpu_uuid: (effective_free_mb, total_mb)}`` for every card.

        Empty when no probe is available.
        """
        self._sweep_stale_locked()
        devices = self._probe_devices()
        if devices is None:
            return {}
        return {d.uuid: (self._effective_free(d), d.total_mb) for d in devices}

    def stats(self) -> dict:
        """Return a snapshot for monitoring / debug endpoints.

        The top-level figures are summed over all cards (identical to the old
        values on a one-card host); ``devices`` carries the per-card rows.
        """
        self._sweep_stale_locked()
        devices = self._probe_devices()
        free_mb, total_mb = aggregate_free_total(devices) if devices else (0, 0)
        rows = [
            {
                "uuid": d.uuid,
                "index": d.index,
                "name": d.name,
                "free_vram_mb": d.free_mb,
                "total_vram_mb": d.total_mb,
                "reserved_vram_mb": self._reserved_by_device.get(d.uuid, 0),
                "effective_free_mb": self._effective_free(d),
            }
            for d in (devices or [])
        ]
        return {
            "probe_available": bool(devices),
            "free_vram_mb": free_mb,
            "total_vram_mb": total_mb,
            "reserved_vram_mb": self._reserved_vram_mb,
            "effective_free_mb": max(0, free_mb - self._reserved_vram_mb),
            "pending_reservations": self.pending_count,
            "ttl_seconds": self._ttl_seconds,
            "devices": rows,
        }

    # ── internal ────────────────────────────────────────────────────

    def _sweep_stale_locked(self, now: float | None = None) -> int:
        """Drop reservations whose age exceeds the TTL, under ``_thread_lock``.

        The lock excludes all three _pending/_reserved_vram_mb mutators —
        the sweep itself, ``release()``, and the commit write in ``reserve()``
        — so a sweep iterating ``_pending`` cannot race a concurrent
        ``release()``/``reserve()`` from another thread (M3, taOS #1992).
        """
        if self._ttl_seconds <= 0:
            return 0

        # M3 fix: use threading.Lock for the synchronous sweep so concurrent
        # available_vram()/stats() calls cannot race with each other's sweep.
        with self._thread_lock:
            now = time.time() if now is None else now
            stale_ids = [
                rid
                for rid, res in self._pending.items()
                if (now - res.created_at) > self._ttl_seconds
            ]
            for rid in stale_ids:
                res = self._pending.pop(rid, None)
                if res is None:
                    continue
                self._reserved_vram_mb -= res.vram_mb
                self._add_device_reserved(res.device_id, -res.vram_mb)
                logger.info(
                    "vram-reservation: reclaimed stale %d MiB for %r (id=%s, "
                    "age=%.0fs > ttl=%.0fs)",
                    res.vram_mb, res.caller, rid,
                    now - res.created_at, self._ttl_seconds,
                )
            if stale_ids and self._reserved_vram_mb < 0:
                # Defensive: never let accounting go negative after reclaim.
                self._reserved_vram_mb = 0
                self._reserved_by_device.clear()
            return len(stale_ids)

    def _effective_free(self, device: GpuDevice) -> int:
        """Free MiB on *device* after this ledger's reservations on it."""
        return max(0, device.free_mb - self._reserved_by_device.get(device.uuid, 0))

    def _pick_device(
        self, devices: list[GpuDevice], vram_mb: int, device_id: str | None,
    ) -> tuple[str | None, int]:
        """Choose the card for a reservation: ``(uuid | None, effective_free)``.

        With *device_id* only that card is a candidate (unknown UUID: refused).
        Otherwise the first card, by index, with room. When nothing fits the
        uuid is None and the free figure is the best card's, for the log.
        """
        candidates = [d for d in devices if device_id in (None, d.uuid)]
        best_free = 0
        for device in candidates:
            free = self._effective_free(device)
            best_free = max(best_free, free)
            if free >= vram_mb:
                return device.uuid, free
        return None, best_free

    def _add_device_reserved(self, device_id: str | None, delta_mb: int) -> None:
        """Adjust the per-card reserved total. Caller holds ``_thread_lock``."""
        if device_id is None:
            return
        left = self._reserved_by_device.get(device_id, 0) + delta_mb
        if left > 0:
            self._reserved_by_device[device_id] = left
        else:
            self._reserved_by_device.pop(device_id, None)

    def _probe_devices(self) -> list[GpuDevice] | None:
        """Probe every card: one :class:`GpuDevice` per GPU, or ``None``.

        An injected ``(free, total)`` probe is a single stand-in card.
        ``None`` (cannot know) is deliberately distinct from a card with
        nothing free: admission fails open on ``None``, matching cluster
        claim_lease semantics.
        """
        if self._probe_override is not None:
            pair = self._probe_override()
            if pair is None:
                return None
            free_mb, total_mb = pair
            return [synthetic_device(free_mb, total_mb)]
        try:
            return probe_local_gpus()
        except Exception:
            logger.debug("vram-reservation: probe failed", exc_info=True)
        return None

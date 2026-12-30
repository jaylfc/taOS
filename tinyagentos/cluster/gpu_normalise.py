"""GPU selection and controller-side normalisation (tsk-m3lqio).

Two related jobs live here, both new logic the file-size ratchet keeps out of
the baselined ``tinyagentos/hardware.py`` and ``cluster/manager.py`` (both at
their baseline, zero headroom):

``primary_gpu`` / ``primary_gpu_info``
    Workers already deployed run old code and keep sending the integrated GPU
    as ``hardware.gpu`` (``detect_hardware`` used to pick ``all_gpus[0]`` and
    the GPU list sorts by PCI address, so an iGPU at 0000:00:02.0 won over a
    discrete card). Every reader of ``hardware["gpu"]`` (``worker_tier_id``,
    ``_get_total_resources``, the optimiser, ``gpu_arbiter``, ...) then
    mis-tiered the worker. ``primary_gpu`` picks the primary COMPUTE card
    instead; ``primary_gpu_info`` is the ``GpuInfo``-object wrapper
    ``detect_hardware`` calls.

``normalize_primary_gpu``
    The controller corrects an OLD worker on ingest: whenever a worker also
    sends a non-empty ``hardware.gpus`` list, ``hardware["gpu"]`` is reset to
    the primary card, so a worker that has not upgraded yet is still tiered
    correctly.
"""

from __future__ import annotations


def primary_gpu(gpus: list[dict]) -> dict:
    """The primary COMPUTE card, not the first by PCI address (tsk-m3lqio).

    Order: an entry that can run compute (cuda/rocm, or type "apple") beats one
    that cannot; then larger vram_mb; then the existing list order (first wins
    a tie). Empty -> {}.
    """
    if not gpus:
        return {}

    return max(enumerate(gpus), key=lambda pair: (*_strength(pair[1]), -pair[0]))[1]


def _strength(card: dict) -> tuple[bool, float]:
    """(can run compute, memory): what makes one card the better one."""
    compute = bool(card.get("cuda") or card.get("rocm") or card.get("type") == "apple")
    vram = card.get("vram_mb")
    return (compute, vram if isinstance(vram, (int, float)) else 0)


def _is_card(entry) -> bool:
    """A worker sent *entry*: does it name a card, with a memory size to count with?

    The route checks ``hardware.gpu`` only, so a list entry with ``vram_mb`` as
    text would reach the tier arithmetic and break the whole cluster list.
    """
    if not isinstance(entry, dict) or (entry.get("type") or "none") == "none":
        return False
    vram = entry.get("vram_mb")
    return vram is None or (isinstance(vram, int) and not isinstance(vram, bool) and vram >= 0)


def primary_gpu_info(gpus):
    """``primary_gpu`` over GpuInfo objects (tsk-m3lqio), for detect_hardware.

    Lazy-imports GpuInfo/asdict from hardware so this module stays importable
    from hardware's own re-export without an import cycle.
    """
    from dataclasses import asdict

    from tinyagentos.hardware import GpuInfo

    if not gpus:
        return GpuInfo()
    return GpuInfo(**primary_gpu([asdict(g) for g in gpus]))


def normalize_primary_gpu(hardware):
    """Set ``hardware["gpu"]`` to the primary COMPUTE card, in place.

    No-op when *hardware* is not a dict, has no ``gpus`` list, or the list is
    empty (a worker that sends only ``hardware.gpu`` is left untouched), and
    when no card of the list is as good as the ``gpu`` that came with it (a
    list of half-filled entries).
    Returns *hardware* so callers can write ``worker.hardware =
    normalize_primary_gpu(hardware)``.
    """
    if isinstance(hardware, dict):
        gpus = hardware.get("gpus")
        # Skip what is not a card instead of failing the worker's heartbeat.
        cards = [g for g in gpus if _is_card(g)] if isinstance(gpus, list) else []
        if cards:
            best, sent = primary_gpu(cards), hardware.get("gpu")
            # A half-filled list must not take away what the worker said about its card.
            if not (isinstance(sent, dict) and _strength(sent) > _strength(best)):
                # Unknown memory counts as none: readers do arithmetic with it.
                hardware["gpu"] = best if best.get("vram_mb") is not None else {**best, "vram_mb": 0}
    return hardware

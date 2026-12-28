"""Card sets for the GPU settings tests: no card, one NVIDIA, one AMD, two mixed.

Names and sizes are fixtures only; the product code must not assume a vendor,
a card model or a card count.
"""
from __future__ import annotations

from tinyagentos.gpu_probe import GpuDevice

NV = GpuDevice(uuid="GPU-nv-0001", index=0, name="NVIDIA Card A", total_mb=16384, used_mb=500)
AMD = GpuDevice(uuid="GPU-amd-0001", index=0, name="AMD Card B", total_mb=16384, used_mb=400)
AMD_SECOND = GpuDevice(uuid="GPU-amd-0002", index=1, name="AMD Card C", total_mb=12288, used_mb=300)

CARD_SETS = {
    "no_cards": [],
    "one_nvidia": [NV],
    "one_amd": [AMD],
    "two_mixed": [NV, AMD_SECOND],
}
WITH_CARDS = [k for k, v in CARD_SETS.items() if v]


def probe_for(name: str):
    cards = CARD_SETS[name]

    def probe():
        return [GpuDevice(d.uuid, d.index, d.name, d.total_mb, d.used_mb) for d in cards]
    return probe

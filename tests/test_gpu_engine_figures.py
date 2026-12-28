"""Memory and time figures per engine in ``gpu_engines`` (#5004, part 2)."""
from __future__ import annotations

import pytest

from tinyagentos.gpu_broker.adapters import DEFAULT_COMFY_MEMORY_MIB, ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.registry import EngineConfigError, parse_engine_specs
from tinyagentos.gpu_probe import GpuDevice


def _spec(kind="comfyui", **extra):
    return parse_engine_specs({"gpu_engines": [
        {"name": "img", "kind": kind, "url": "http://engine.test", **extra}]})[0]


async def _figures(adapter):
    est = await adapter.estimate({})
    return await adapter.memory_needed({}), est.load_s, est.run_s


@pytest.mark.asyncio
async def test_without_figures_nothing_changes():
    assert await _figures(ComfyUIAdapter(_spec())) == (DEFAULT_COMFY_MEMORY_MIB, 15.0, 45.0)
    assert await _figures(StrataCtlAdapter(_spec("strata-ctl"), "t")) == (None, 35.0, 0.0)


@pytest.mark.asyncio
async def test_the_configured_figures_are_used():
    figures = {"memory_mib": 4096, "load_s": 5, "run_s": 12.5}
    assert await _figures(ComfyUIAdapter(_spec(**figures))) == (4096, 5, 12.5)
    assert await _figures(StrataCtlAdapter(_spec("strata-ctl", **figures), "t")) == (4096, 5, 12.5)


@pytest.mark.asyncio
async def test_one_figure_leaves_the_others_at_their_default():
    assert await _figures(ComfyUIAdapter(_spec(memory_mib=4096))) == (4096, 15.0, 45.0)


@pytest.mark.asyncio
async def test_zero_seconds_is_a_figure_not_a_missing_one():
    assert await _figures(ComfyUIAdapter(_spec(load_s=0, run_s=0))) == (DEFAULT_COMFY_MEMORY_MIB, 0, 0)


@pytest.mark.asyncio
async def test_null_reads_as_not_set():
    spec = _spec(memory_mib=None, load_s=None, run_s=None)
    assert await _figures(ComfyUIAdapter(spec)) == (DEFAULT_COMFY_MEMORY_MIB, 15.0, 45.0)


@pytest.mark.parametrize("value", [True, False, "4096", "", 0, -1, 4096.5, float("nan"), float("inf"), [4096]])
def test_a_wrong_memory_figure_is_refused(value):
    with pytest.raises(EngineConfigError, match="'img': memory_mib must be a whole number above 0"):
        _spec(memory_mib=value)


@pytest.mark.parametrize("key", ["load_s", "run_s"])
@pytest.mark.parametrize("value", [True, False, "15", "", -0.1, float("nan"), float("inf"), float("-inf"),
                                   10 ** 400, [15]])
def test_a_wrong_time_figure_is_refused(key, value):
    with pytest.raises(EngineConfigError, match=f"'img': {key} must be a number of seconds, 0 or more"):
        _spec(**{key: value})


@pytest.mark.asyncio
async def test_a_small_card_takes_a_job_once_the_engine_says_what_it_needs(tmp_path):
    """The case from the issue: a 6 GB card is refused every picture at the default figure."""
    from tinyagentos.gpu_broker.placement_resolve import resolve
    from tinyagentos.gpu_placement_store import GpuPlacementStore

    store = GpuPlacementStore(tmp_path / "placement.db")
    await store.init()
    try:
        card = GpuDevice(uuid="GPU-a", index=0, name="Card", total_mb=6144, used_mb=0)

        async def cards(spec):
            need = await ComfyUIAdapter(spec).memory_needed({})
            return (await resolve(store, [card], engine="img", need_mb=need)).devices

        assert await cards(_spec()) == []
        assert await cards(_spec(memory_mib=4096)) == [card]
    finally:
        await store.close()

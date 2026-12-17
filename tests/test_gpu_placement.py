"""GPU placement records and the "which cards may X use" read API (tsk-ew4mtd)."""

from __future__ import annotations

import pytest
import pytest_asyncio

from tinyagentos.gpu_placement import PlacementError, make_placement
from tinyagentos.gpu_placement_store import GpuPlacementStore
from tinyagentos.gpu_probe import GpuDevice

A = GpuDevice("GPU-aaaa", 0, "RTX 3090", 24576, 0)
B = GpuDevice("GPU-bbbb", 1, "RTX 3060", 12288, 0)
CARDS = [B, A]


@pytest_asyncio.fixture
async def store(tmp_path):
    s = GpuPlacementStore(tmp_path / "placement.db")
    await s.init()
    yield s
    await s.close()


@pytest.mark.asyncio
async def test_no_row_defaults_to_any_card_and_no_cap(store):
    p = await store.get("model", "qwen")
    assert p.is_any and p.ram_limit_mib is None
    assert await store.allowed_devices("model", "qwen", CARDS) == [A, B]
    assert await store.ram_limit_mib("model", "qwen") is None


@pytest.mark.asyncio
async def test_pin_to_one_card_by_uuid(store):
    await store.set("engine", "comfyui", gpus=["GPU-bbbb"])
    assert await store.allowed_devices("engine", "comfyui", CARDS) == [B]


@pytest.mark.asyncio
async def test_pin_to_set_of_cards_mixing_index_and_uuid(store):
    await store.set("app", "studio", gpus=[0, "GPU-bbbb"], ram_limit_mib=8192)
    assert await store.allowed_devices("app", "studio", CARDS) == [A, B]
    assert await store.ram_limit_mib("app", "studio") == 8192


@pytest.mark.asyncio
async def test_pinned_to_missing_card_is_empty_not_any(store):
    await store.set("model", "m", gpus=["GPU-gone"])
    assert await store.allowed_devices("model", "m", CARDS) == []


@pytest.mark.asyncio
async def test_set_replaces_and_delete_restores_default(store):
    await store.set("model", "m", gpus=[1])
    await store.set("model", "m", gpus="any", ram_limit_mib=None)
    assert (await store.get("model", "m")).is_any
    await store.set("model", "m", gpus=[1])
    assert await store.delete("model", "m") is True
    assert await store.delete("model", "m") is False
    assert (await store.get("model", "m")).is_any


@pytest.mark.asyncio
async def test_subjects_do_not_collide_across_kinds(store):
    await store.set("app", "x", gpus=[0])
    await store.set("model", "x", gpus=[1])
    assert (await store.get("app", "x")).gpus == ("0",)
    assert (await store.get("model", "x")).gpus == ("1",)
    assert [p.kind for p in await store.list()] == ["app", "model"]
    assert [p.kind for p in await store.list("model")] == ["model"]


@pytest.mark.asyncio
async def test_placement_survives_reopen(tmp_path):
    path = tmp_path / "p.db"
    first = GpuPlacementStore(path)
    await first.init()
    await first.set("engine", "e", gpus=["GPU-aaaa"], ram_limit_mib=4096)
    await first.close()
    second = GpuPlacementStore(path)
    await second.init()
    p = await second.get("engine", "e")
    await second.close()
    assert p.to_dict() == {
        "kind": "engine", "id": "e", "gpus": ["GPU-aaaa"], "ram_limit_mib": 4096, "vram_budget_mib": None,
    }


@pytest.mark.parametrize(
    "kind,subject,gpus,ram",
    [
        ("service", "x", "any", None),
        ("app", "", "any", None),
        ("app", "x", [], None),
        ("app", "x", [True], None),
        ("app", "x", ["any"], None),
        ("app", "x", "any", 0),
        ("app", "x", "any", -5),
        ("app", "x", "any", True),
        ("app", "x", "any", "8g"),
    ],
)
def test_bad_values_are_refused(kind, subject, gpus, ram):
    with pytest.raises(PlacementError):
        make_placement(kind, subject, gpus, ram)


@pytest.mark.asyncio
async def test_bad_set_stores_nothing(store):
    with pytest.raises(PlacementError):
        await store.set("app", "x", gpus=[], ram_limit_mib=1)
    assert await store.list() == []

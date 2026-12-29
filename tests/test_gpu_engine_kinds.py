"""One table of engine kinds (#5004, part 3): a new kind is one entry, the sentences stay."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from helpers.gpu_queue_fakes import World, install
from tinyagentos.gpu_broker import queue_config
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import (
    EngineConfigError,
    EngineSpec,
    image_engine_names,
    lifecycle_ctl,
    parse_engine_specs,
)
from tinyagentos.gpu_broker.service import get_broker
from tinyagentos.gpu_broker.subjects import SubjectList
from tinyagentos.gpu_placement_store import GpuPlacementStore

STRATA = {"name": "strata", "kind": "strata-ctl", "url": "http://s.test", "token_secret": "S", "default": True}
COMFY = {"name": "comfyui", "kind": "comfyui", "url": "http://c.test"}


class NewAdapter:
    def __init__(self, spec, token):
        self.spec, self.name, self.token = spec, spec.name, token


@pytest.fixture
def new_kind(monkeypatch):
    """A third kind, added the way a new engine would be: one entry in the table."""
    from tinyagentos.gpu_broker import engine_kinds

    async def build(spec, token):
        return NewAdapter(spec, await token(spec.token_secret, f"engine {spec.name}"))

    kind = engine_kinds.EngineKind("other", runs_images=True, url_is_ctl=True, build=build)
    monkeypatch.setitem(engine_kinds.ENGINE_KINDS, "other", kind)
    return {"name": "new", "kind": "other", "url": "http://n.test", "token_secret": "N"}


async def _get_broker(tmp_path, monkeypatch, engines, secrets, **server):
    install(monkeypatch, World())
    monkeypatch.setattr("tinyagentos.gpu_probe.shutil.which", lambda _name: None)
    qs, ps = QueueStore(tmp_path / "q.db"), GpuPlacementStore(tmp_path / "p.db")
    await qs.init()
    await ps.init()

    async def get(name, **_kwargs):
        return {"value": secrets[name]} if name in secrets else None

    state = SimpleNamespace(
        config=SimpleNamespace(server={"gpu_engines": engines, **({"gpu_image_engine": server["image_engine"]} if server else {})}), secrets=SimpleNamespace(get=get),
        gpu_queue_store=qs, gpu_placement_store=ps, data_dir=tmp_path,
        chat_messages=None, chat_channels=None, chat_hub=None, cluster_manager=None)
    return await get_broker(SimpleNamespace(state=state))


@pytest.mark.asyncio
async def test_a_new_kind_is_one_entry(tmp_path, monkeypatch, new_kind):
    spec, = parse_engine_specs({"gpu_engines": [new_kind]})
    assert image_engine_names([spec]) == ["new"]
    assert lifecycle_ctl(spec) == "self"
    subjects = SubjectList([])
    subjects.add_engine(spec)
    row, = subjects.view({})["subjects"]
    assert row["enforced"]["vram_budget"] is True and row["restart"]["supported"] is True

    broker = await _get_broker(tmp_path, monkeypatch, [STRATA, new_kind], {"S": "tok-s", "N": "tok-n"})
    try:
        assert isinstance(broker.adapters["new"], NewAdapter) and broker.adapters["new"].token == "tok-n"
        assert broker.image_engine == "new"
        assert queue_config.image_engines(broker) == ["new"]
    finally:
        await broker.stop()


def test_a_new_kind_is_named_when_another_one_is_refused(new_kind):
    with pytest.raises(EngineConfigError, match=r"kind in \('strata-ctl', 'comfyui', 'blender', 'other'\)"):
        parse_engine_specs({"gpu_engines": [{**COMFY, "kind": "nope"}]})


@pytest.mark.parametrize("kind", ["nope", None, ["comfyui"], {}])
def test_the_refusal_of_an_unknown_kind_reads_as_before(kind):
    entry = {**COMFY, "kind": kind}
    with pytest.raises(EngineConfigError) as err:
        parse_engine_specs({"gpu_engines": [entry]})
    assert str(err.value) == (
        f"gpu_engines entry needs name, kind in ('strata-ctl', 'comfyui', 'blender') and url: {entry!r}")


def test_a_spec_of_an_unknown_kind_runs_no_images_and_has_no_ctl():
    spec = EngineSpec("x", "nope", "http://x.test")
    assert image_engine_names([spec]) == [] and lifecycle_ctl(spec) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("engines,sentence", [
    ([STRATA, COMFY], "secret 'S' for engine strata is not set"),
    ([{**STRATA, "token_secret": None}, COMFY], "secret None for engine strata is not set"),
    ([{**COMFY, "ctl_url": "http://ctl.test", "ctl_token_secret": "C"}],
     "secret 'C' for comfy-ctl of comfyui is not set"),
    ([{**COMFY, "ctl_url": "http://ctl.test"}], "secret None for comfy-ctl of comfyui is not set"),
])
async def test_a_missing_secret_reads_as_before(tmp_path, monkeypatch, engines, sentence):
    with pytest.raises(RuntimeError) as err:
        await _get_broker(tmp_path, monkeypatch, engines, {})
    assert str(err.value) == sentence


@pytest.mark.asyncio
async def test_both_kinds_get_their_adapter_and_token(tmp_path, monkeypatch):
    comfy = {**COMFY, "ctl_url": "http://ctl.test", "ctl_token_secret": "C"}
    broker = await _get_broker(tmp_path, monkeypatch, [STRATA, comfy], {"S": "tok-s", "C": "tok-c"})
    try:
        kinds = {name: type(a).__name__ for name, a in broker.adapters.items()}
        assert kinds == {"strata": "StrataCtlAdapter", "comfyui": "ComfyUIAdapter"}
        assert broker.adapters["strata"]._token == "tok-s"
        assert broker.adapters["comfyui"].ctl._token == "tok-c"
        assert (broker.image_engine, broker.default_engine) == ("comfyui", "strata")
    finally:
        await broker.stop()


@pytest.mark.asyncio
async def test_a_configured_engine_without_images_never_gets_picture_jobs(tmp_path, monkeypatch):
    """The first engine that makes images takes over, as when an engine changes later."""
    broker = await _get_broker(tmp_path, monkeypatch, [STRATA, COMFY], {"S": "tok-s"}, image_engine="strata")
    try:
        assert broker.image_engine == "comfyui"
        assert broker.qcfg.gpu_image_engine == "comfyui"
    finally:
        await broker.stop()

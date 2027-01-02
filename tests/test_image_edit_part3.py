"""Part 3 of #4491, first PR: background removal joins the image-edit
service, and the controller routes to it when the service can serve it.

Service side: the /v1/remove-bg endpoint (U2-Net), the /v1/models
listing rule (a model appears only when its weights are really on
disk), and idle unload for every engine. Controller side: the adapter
reports the capabilities the probed service actually has, the catalog
trusts that report over the static per-type map, and
/api/images/remove-bg prefers image-edit over IOPaint, falling back
for older services and IOPaint-only installs.
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import httpx
import numpy as np
import pytest
import respx
from PIL import Image

# Importing the helpers puts services/image-edit on sys.path, so it comes first.
from image_edit_helper import (
    FakeU2netSession,
    b64,
    make_client,
    make_removebg_client,
    png_bytes,
    subject_image,
)

from image_edit import weights as weights_mod
from image_edit.config import Settings
from image_edit.engine import LamaEngine

ROOT = Path(__file__).resolve().parent.parent


def _touch_weights(tmp_path: Path, weights) -> None:
    """A sparse file of exactly the pinned size: weights_present()
    checks presence by size (the hash is verified before any load)."""
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    with (model_dir / weights.filename).open("wb") as fh:
        fh.truncate(weights.size)


# ------------------------------------------------------------- /v1/models

def test_models_omits_u2net_until_its_weights_are_present(tmp_path):
    client = make_client(tmp_path)
    ids = [m["id"] for m in client.get("/v1/models").json()["models"]]
    # realesr is listed from the start: its weights are bundled with
    # the service (part 3, second PR), so they are really present.
    assert ids == ["lama", "realesr"]

    _touch_weights(tmp_path, weights_mod.U2NET)
    client = make_client(tmp_path)
    models = {m["id"]: m for m in client.get("/v1/models").json()["models"]}
    assert set(models) == {"lama", "u2net", "realesr"}
    u2net = models["u2net"]
    assert u2net["op"] == "remove-bg"
    # U-2-Net's own LICENSE, re-checked when the weights were pinned.
    assert u2net["license"] == "Apache-2.0"
    assert u2net["license_class"] == "permissive"
    assert u2net["weights"] == "present"


def test_health_models_lists_only_models_with_weights_present(tmp_path):
    client = make_client(tmp_path)
    # Only the bundled upscale weights are present in a fresh model dir.
    assert set(client.get("/health").json()["models"]) == {"realesr"}

    _touch_weights(tmp_path, weights_mod.U2NET)
    client = make_client(tmp_path)
    models = client.get("/health").json()["models"]
    assert set(models) == {"u2net", "realesr"}
    assert models["u2net"] == {"weights_present": True, "loaded": False}


# ------------------------------------------------------------- /v1/remove-bg

def test_remove_bg_returns_the_subject_on_transparency(tmp_path):
    client = make_removebg_client(tmp_path)
    pixels = subject_image()
    resp = client.post("/v1/remove-bg", json={"image": b64(png_bytes(Image.fromarray(pixels)))})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    result = Image.open(io.BytesIO(resp.content))
    assert result.mode == "RGBA"
    assert result.size == (pixels.shape[1], pixels.shape[0])
    array = np.asarray(result)
    # RGB is the input's, untouched; alpha is the model's subject map.
    # (Assertions stay a few px from the x=32 edge: the mask's resize
    # back to the picture's size resamples, so the boundary column
    # itself blends -- the interiors are exact.)
    assert np.array_equal(array[:, :, :3], pixels)
    assert (array[:, :28, 3] == 255).all()
    assert (array[:, 36:, 3] == 0).all()


def test_remove_bg_multiplies_the_inputs_own_alpha(tmp_path):
    """A picture that already carries transparency keeps it: the result
    alpha is the model's map times the input alpha, never more opaque
    than the input was."""
    client = make_removebg_client(tmp_path)
    pixels = subject_image()
    rgba = np.dstack([pixels, np.full(pixels.shape[:2], 128, dtype=np.uint8)])
    resp = client.post("/v1/remove-bg", json={"image": b64(png_bytes(Image.fromarray(rgba)))})
    assert resp.status_code == 200
    array = np.asarray(Image.open(io.BytesIO(resp.content)))
    assert (array[:, :28, 3] == 128).all()
    assert (array[:, 36:, 3] == 0).all()


def test_remove_bg_rejects_an_undecodable_image(tmp_path):
    client = make_removebg_client(tmp_path)
    resp = client.post("/v1/remove-bg", json={"image": b64(b"not an image")})
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_remove_bg_requires_the_image_field(tmp_path):
    client = make_removebg_client(tmp_path)
    resp = client.post("/v1/remove-bg", json={})
    assert resp.status_code == 400


def test_remove_bg_refuses_dimensions_over_the_limit_before_decoding(tmp_path):
    client = make_removebg_client(tmp_path, max_dimension=32)
    pixels = subject_image()  # 64 px wide, over the 32 px test limit
    resp = client.post("/v1/remove-bg", json={"image": b64(png_bytes(Image.fromarray(pixels)))})
    assert resp.status_code == 413


# ------------------------------------------------------------- idle unload

class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_engines_unload_after_a_quiet_period(tmp_path):
    clock = _Clock()
    calls = {"lama": 0, "u2net": 0}

    def lama_factory():
        calls["lama"] += 1
        from image_edit_helper import FakeSession

        return FakeSession()

    def u2net_factory():
        calls["u2net"] += 1
        return FakeU2netSession()

    from image_edit.removebg import RemoveBgEngine

    lama = LamaEngine(session_factory=lama_factory, unload_after_seconds=60, clock=clock)
    removebg = RemoveBgEngine(session_factory=u2net_factory, unload_after_seconds=60, clock=clock)
    pixels = subject_image()
    from image_edit_helper import image_and_mask

    img, msk = image_and_mask(40, 40)
    lama.inpaint(img, msk)
    removebg.remove_background(pixels, None)
    assert lama.loaded and removebg.loaded

    clock.now += 59
    assert lama.unload_if_idle() is False
    assert removebg.unload_if_idle() is False
    clock.now += 2
    assert lama.unload_if_idle() is True
    assert removebg.unload_if_idle() is True
    assert not lama.loaded and not removebg.loaded

    # The next request loads again; unloading is not a shutdown.
    lama.inpaint(img, msk)
    removebg.remove_background(pixels, None)
    assert calls == {"lama": 2, "u2net": 2}


def test_unload_is_disabled_by_default_and_configurable():
    assert Settings.from_env({}).unload_after_seconds == 300
    assert Settings.from_env({"TAOS_IMAGE_EDIT_UNLOAD_AFTER_SECONDS": "0"}).unload_after_seconds == 0
    with pytest.raises(ValueError):
        Settings.from_env({"TAOS_IMAGE_EDIT_UNLOAD_AFTER_SECONDS": "-5"})


# ------------------------------------------------------------------ adapter

def _adapter_handler(models_entries, models_status=200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "service": "image-edit"})
        if request.url.path == "/v1/models":
            return httpx.Response(models_status, json={"models": models_entries})
        return httpx.Response(404)

    return handler


@pytest.mark.asyncio
async def test_adapter_reports_capabilities_from_the_probed_models():
    from tinyagentos.backend_adapters import ImageEditAdapter

    lama = {"id": "lama", "op": "inpaint", "weights": "present"}
    u2net = {"id": "u2net", "op": "remove-bg", "weights": "present"}
    transport = httpx.MockTransport(_adapter_handler([lama, u2net]))
    async with httpx.AsyncClient(transport=transport) as client:
        result = await ImageEditAdapter().health(client, "http://ie:30910")
    assert result["status"] == "ok"
    assert result["capabilities"] == ["background-removal", "image-editing"]


@pytest.mark.asyncio
async def test_adapter_reports_erase_only_for_an_older_service():
    from tinyagentos.backend_adapters import ImageEditAdapter

    lama = {"id": "lama", "op": "inpaint", "weights": "missing"}
    transport = httpx.MockTransport(_adapter_handler([lama]))
    async with httpx.AsyncClient(transport=transport) as client:
        result = await ImageEditAdapter().health(client, "http://ie:30910")
    assert result["capabilities"] == ["image-editing"]


@pytest.mark.asyncio
async def test_adapter_omits_capabilities_when_the_models_probe_fails():
    """No capability report is better than a wrong one: when /v1/models
    cannot be read, the catalog falls back to the static per-type map."""
    from tinyagentos.backend_adapters import ImageEditAdapter

    transport = httpx.MockTransport(_adapter_handler([], models_status=500))
    async with httpx.AsyncClient(transport=transport) as client:
        result = await ImageEditAdapter().health(client, "http://ie:30910")
    assert result["status"] == "ok"
    assert "capabilities" not in result


# ------------------------------------------------------------------ catalog

@pytest.mark.asyncio
async def test_catalog_trusts_the_probed_capabilities_for_image_edit():
    from tinyagentos.scheduler.backend_catalog import BackendCatalog

    async def probe(backend: dict) -> dict:
        return {
            "status": "ok",
            "response_ms": 1,
            "models": [{"name": "lama", "size_mb": 0}, {"name": "u2net", "size_mb": 0}],
            "capabilities": ["background-removal", "image-editing"],
        }

    backends = [{"name": "ie", "type": "image-edit", "url": "http://ie",
                 "priority": 1, "enabled": True}]
    catalog = BackendCatalog(backends=backends, probe_fn=probe, interval_seconds=3600)
    await catalog.start()
    await catalog.wait_initial_probe()
    try:
        assert [b.name for b in catalog.backends_with_capability("background-removal")] == ["ie"]
        assert [b.name for b in catalog.backends_with_capability("image-editing")] == ["ie"]
    finally:
        await catalog.stop()


@pytest.mark.asyncio
async def test_catalog_falls_back_to_the_type_map_without_a_report():
    from tinyagentos.scheduler.backend_catalog import BackendCatalog

    async def probe(backend: dict) -> dict:
        return {"status": "ok", "response_ms": 1, "models": [{"name": "lama", "size_mb": 0}]}

    backends = [{"name": "ie", "type": "image-edit", "url": "http://ie",
                 "priority": 1, "enabled": True}]
    catalog = BackendCatalog(backends=backends, probe_fn=probe, interval_seconds=3600)
    await catalog.start()
    await catalog.wait_initial_probe()
    try:
        assert catalog.backends_with_capability("background-removal") == []
        assert [b.name for b in catalog.backends_with_capability("image-editing")] == ["ie"]
    finally:
        await catalog.stop()


@pytest.mark.asyncio
async def test_catalog_keeps_probed_capabilities_when_a_later_probe_has_no_report():
    """A round where /health answers but the /v1/models probe fails
    carries no capability report at all (the adapter omits the key).
    That must not strip capabilities an earlier round established —
    only a fresh report may replace them (CodeRabbit review on PR
    #5270)."""
    from tinyagentos.scheduler.backend_catalog import BackendCatalog

    rounds = [
        {
            "status": "ok",
            "response_ms": 1,
            "models": [{"name": "u2net", "size_mb": 0}],
            "capabilities": ["background-removal", "image-editing"],
        },
        {"status": "ok", "response_ms": 1, "models": []},
    ]

    async def probe(backend: dict) -> dict:
        return rounds.pop(0) if rounds else {"status": "ok", "response_ms": 1, "models": []}

    backends = [{"name": "ie", "type": "image-edit", "url": "http://ie",
                 "priority": 1, "enabled": True}]
    catalog = BackendCatalog(backends=backends, probe_fn=probe, interval_seconds=3600)
    await catalog.start()
    await catalog.wait_initial_probe()
    try:
        assert [b.name for b in catalog.backends_with_capability("background-removal")] == ["ie"]
        await catalog._probe_all()
        assert [b.name for b in catalog.backends_with_capability("background-removal")] == ["ie"]
        assert [b.name for b in catalog.backends_with_capability("image-editing")] == ["ie"]
    finally:
        await catalog.stop()


# ------------------------------------------------------------------ the client

def _png_b64(width=8, height=8, color=(20, 120, 200)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _jpeg_with_exif(width: int, height: int, orientation: int) -> str:
    img = Image.new("RGB", (width, height), (200, 30, 30))
    exif = Image.Exif()
    exif[274] = orientation
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return base64.b64encode(buf.getvalue()).decode()


@pytest.mark.asyncio
@respx.mock
async def test_client_remove_background_posts_image_only():
    from tinyagentos.routes.images_edit import ImageEditClient

    result_png = base64.b64decode(_png_b64(color=(1, 2, 3)))
    route = respx.post("http://ie:30910/v1/remove-bg").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    out = await ImageEditClient("http://ie:30910").remove_background(_png_b64())
    assert route.called
    payload = json.loads(route.calls.last.request.content)
    assert set(payload) == {"image"}
    assert out == result_png


@pytest.mark.asyncio
@respx.mock
async def test_client_remove_background_uprights_a_turned_photo():
    """A turned phone photo goes through the same EXIF step as erase:
    stored 8x16 with orientation 6 is viewed (and sent) as 16x8."""
    from tinyagentos.routes.images_edit import ImageEditClient

    route = respx.post("http://ie:30910/v1/remove-bg").mock(
        return_value=httpx.Response(200, content=base64.b64decode(_png_b64()),
                                    headers={"content-type": "image/png"}))
    await ImageEditClient("http://ie:30910").remove_background(_jpeg_with_exif(8, 16, 6))
    payload = json.loads(route.calls.last.request.content)
    sent = Image.open(io.BytesIO(base64.b64decode(payload["image"])))
    assert sent.size == (16, 8)


# ------------------------------------------------------------- real model

@pytest.mark.skipif(
    __import__("os").environ.get("TAOS_IMAGE_EDIT_REAL_MODEL") != "1",
    reason="real-model test is opt-in (TAOS_IMAGE_EDIT_REAL_MODEL=1); skipped in CI",
)
def test_remove_bg_with_real_u2net_model(tmp_path):
    from image_edit.removebg import build_removebg_engine

    settings = Settings.from_env()
    engine = build_removebg_engine(settings)
    # A bright centred square on a dark ground: the salient subject.
    pixels = np.zeros((240, 320, 3), dtype=np.uint8)
    pixels[60:180, 110:210] = (240, 240, 240)
    _rgb, alpha = engine.remove_background(pixels, None)
    assert alpha.shape == pixels.shape[:2]
    assert alpha[120, 160] > 200  # the subject is kept
    assert alpha[5, 5] < 60  # the corners are background


def test_lazy_session_get_never_returns_none_when_the_reaper_races():
    """LazySession.get() must return the session it acquired even if
    the idle reaper unloads it in the same instant: the reference and
    the last-used timestamp are taken under the lock (CodeRabbit
    review on PR #5267).

    The interleaving is forced, not hoped for. The racing clock
    starts the reaper and then asserts its checkpoints before get()
    may proceed: the reaper must have started, and — whenever the
    session lock is not held, which is the old get()'s situation —
    the reaper must have run to completion, so the unload really has
    happened (or really has been refused) before get() reads the
    session reference. On the fixed get() the clock runs with the
    lock held, the reaper blocks on it, and completion is only
    possible after get() returns — the workers are joined at the end
    and must have finished without unloading anything.
    """
    import threading

    from image_edit.engine import LazySession

    now = {"t": 1000.0}
    session_obj = object()
    state = {"in_wrapper": False, "spawns": 0}
    reapers = []
    holder = None

    def racing_clock():
        if state["in_wrapper"] or state["spawns"] >= 2:
            return now["t"]
        state["in_wrapper"] = True
        state["spawns"] += 1
        attempted = threading.Event()
        finished = threading.Event()
        real_unload = holder.unload_if_idle

        def reaper():
            attempted.set()
            try:
                real_unload()
            finally:
                finished.set()

        try:
            thread = threading.Thread(target=reaper, daemon=True)
            reapers.append(thread)
            thread.start()
            assert attempted.wait(timeout=10), "the reaper never started"
            if not holder._lock.locked():
                # The old get() updated its timestamp and read the
                # session back with no lock held: the reaper can
                # complete, and the race is only exercised if it has.
                assert finished.wait(timeout=10), "the reaper never completed"
        finally:
            state["in_wrapper"] = False
        return now["t"]

    holder = LazySession(
        lambda: session_obj,
        model_label="test",
        unload_after_seconds=10,
        clock=racing_clock,
    )
    assert holder.get() is session_obj
    now["t"] += 100  # idle-expired: the reaper is entitled to unload
    assert holder.get() is session_obj
    for thread in reapers:
        thread.join(timeout=10)
        assert not thread.is_alive()
    assert holder.loaded

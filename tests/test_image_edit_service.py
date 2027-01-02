"""Image-edit service: endpoints, erase behaviour, admission and settings.

The one real-model test at the bottom is opt-in: it is skipped unless
TAOS_IMAGE_EDIT_REAL_MODEL=1, so CI never downloads the 208 MB weights.
"""

from __future__ import annotations

import asyncio
import io
import os
import threading

import numpy as np
import pytest
from PIL import Image

# Importing the helpers puts services/image-edit on sys.path, so it comes first.
from image_edit_helper import (
    b64,
    FakeSession,
    image_and_mask,
    make_client,
    make_settings,
    png_bytes,
)

from httpx import ASGITransport, AsyncClient
from image_edit import engine as engine_mod
from image_edit.app import InferenceGate, _ServiceBusyError, create_app
from image_edit.config import Settings
from image_edit.engine import LamaEngine, _to_model_mask


def test_health_reports_service_state(tmp_path):
    client = make_client(tmp_path)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "image-edit"
    assert body["device"] == "cpu"
    assert body["threads"] == 2
    assert body["weights_present"] is False
    assert body["model_loaded"] is False


def test_models_lists_lama_with_licence(tmp_path):
    client = make_client(tmp_path)
    resp = client.get("/v1/models")
    assert resp.status_code == 200
    models = resp.json()["models"]
    # The bundled upscale weights (part 3 of #4491) are present in the
    # package, so realesr is listed alongside lama from the start.
    assert {m["id"] for m in models} == {"lama", "realesr"}
    model = next(m for m in models if m["id"] == "lama")
    assert model["id"] == "lama"
    assert model["op"] == "inpaint"
    # Carve/LaMa-ONNX model card, re-checked when the weights were pinned.
    assert model["license"] == "Apache-2.0"
    assert model["license_class"] == "permissive"
    assert model["device"] == "cpu"
    assert model["loaded"] is False


def test_inpaint_rejects_missing_fields(tmp_path):
    client = make_client(tmp_path)
    resp = client.post("/v1/inpaint", json={"image": b64(b"x")})
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_inpaint_keeps_pixels_outside_mask_unchanged(tmp_path):
    client = make_client(tmp_path)
    pixels, mask = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    result = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGB"))
    assert result.shape == pixels.shape
    outside = mask < 128
    assert np.array_equal(result[outside], pixels[outside])
    # The fake session fills the masked region with pure green; the
    # centre of the mask is far from any crop edge, so it must be green
    # (allowing one pixel of resize slack in each channel).
    centre = result[80, 100].astype(int)
    assert centre[1] > 200 and centre[0] < 55 and centre[2] < 55


def test_inpaint_with_empty_mask_returns_image_unchanged(tmp_path):
    client = make_client(tmp_path)
    pixels, _ = image_and_mask()
    empty_mask = np.zeros(pixels.shape[:2], dtype=np.uint8)
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(png_bytes(Image.fromarray(empty_mask))),
        },
    )
    assert resp.status_code == 200
    result = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGB"))
    assert np.array_equal(result, pixels)


@pytest.mark.parametrize(
    "size,line_at",
    [(1024, 0), (1000, 1)],
)
def test_model_mask_preserves_one_pixel_strokes(size, line_at):
    mask = np.zeros((size, size), dtype=bool)
    mask[:, line_at] = True
    model_mask = _to_model_mask(mask)
    assert model_mask.shape == (1, 1, 512, 512)
    assert model_mask.max() == 1.0


def test_mask_bounds_do_not_collect_pixel_coordinates(tmp_path, monkeypatch):
    real_nonzero = engine_mod.np.nonzero

    def forbidden_nonzero(array, *args, **kwargs):
        if getattr(array, "ndim", 0) > 1:
            raise AssertionError("np.nonzero collected per-pixel coordinates")
        return real_nonzero(array, *args, **kwargs)

    monkeypatch.setattr(engine_mod.np, "nonzero", forbidden_nonzero)
    engine = LamaEngine(session_factory=lambda: FakeSession())
    pixels, mask = image_and_mask(40, 40)
    result = engine.inpaint(pixels, mask)
    assert result.shape == pixels.shape


class SlowSession:
    """A fake session that blocks until released, tracking overlap."""

    input_names = ("image", "mask")

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.calls = 0

    def run(self, feeds):
        with self._lock:
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        self.started.set()
        try:
            if not self.release.wait(timeout=5):
                raise RuntimeError("test session was never released")
            return FakeSession().run(feeds)
        finally:
            with self._lock:
                self.active -= 1


def test_inpaint_serialises_inference_and_health_stays_live(tmp_path):
    session = SlowSession()
    settings = make_settings(tmp_path)
    engine = LamaEngine(session_factory=lambda: session)
    app = create_app(settings=settings, engine=engine)
    pixels, mask = image_and_mask(40, 40)
    payload = {
        "image": b64(png_bytes(Image.fromarray(pixels))),
        "mask": b64(png_bytes(Image.fromarray(mask))),
    }

    async def scenario():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            first = asyncio.create_task(client.post("/v1/inpaint", json=payload))
            started = await asyncio.to_thread(session.started.wait, 5)
            assert started
            health = await client.get("/health")
            assert health.status_code == 200
            second = asyncio.create_task(client.post("/v1/inpaint", json=payload))
            for _ in range(200):
                if app.state.inference_gate.waiting == 1:
                    break
                await asyncio.sleep(0.01)
            assert app.state.inference_gate.waiting == 1
            third = await client.post("/v1/inpaint", json=payload)
            assert third.status_code == 503
            assert "busy" in third.json()["error"]
            session.release.set()
            first_resp, second_resp = await asyncio.gather(first, second)
            assert first_resp.status_code == 200
            assert second_resp.status_code == 200

    asyncio.run(scenario())
    assert session.calls == 2
    assert session.max_active == 1


def test_gate_admission_counts_the_handoff_moment(tmp_path):
    """The handoff moment: one running, one waiting; release
    the first and, in the same loop step, send two more. Never more
    than max_waiting may wait: exactly one of the two latecomers is
    admitted (as the single waiter) and the other is refused."""
    gate = InferenceGate(max_waiting=1)
    outcomes = {}

    async def hold(name, entered, release):
        try:
            async with gate.acquire():
                outcomes[name] = "ran"
                entered.set()
                await release.wait()
        except _ServiceBusyError:
            outcomes[name] = "busy"

    async def scenario():
        first_entered, first_release = asyncio.Event(), asyncio.Event()
        second_entered, second_release = asyncio.Event(), asyncio.Event()
        late_entered, late_release = asyncio.Event(), asyncio.Event()
        first = asyncio.create_task(hold("first", first_entered, first_release))
        await first_entered.wait()
        second = asyncio.create_task(hold("second", second_entered, second_release))
        for _ in range(200):
            if gate.waiting == 1:
                break
            await asyncio.sleep(0.01)
        assert gate.waiting == 1
        # Release the first and, in the same loop step (no await in
        # between), send two more requests.
        first_release.set()
        third = asyncio.create_task(hold("third", late_entered, late_release))
        fourth = asyncio.create_task(hold("fourth", late_entered, late_release))
        await second_entered.wait()
        assert gate.waiting <= 1
        second_release.set()
        await late_entered.wait()
        assert gate.waiting == 0
        late_release.set()
        await asyncio.gather(first, second, third, fourth)

    asyncio.run(scenario())
    assert outcomes["first"] == "ran"
    assert outcomes["second"] == "ran"
    assert sorted([outcomes["third"], outcomes["fourth"]]) == ["busy", "ran"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"threads": 0},
        {"threads": -1},
        {"max_upload_bytes": 0},
        {"max_upload_bytes": -1},
        {"max_dimension": 0},
        {"max_dimension": -1},
    ],
)
def test_settings_refuse_non_positive_limits(tmp_path, overrides):
    with pytest.raises(ValueError):
        make_settings(tmp_path, **overrides)


def test_default_port_is_in_the_taos_range():
    settings = Settings.from_env({})
    assert settings.port == 30910
    assert 30000 <= settings.port <= 32767


def test_non_loopback_bind_host_is_refused():
    with pytest.raises(ValueError):
        Settings.from_env({"TAOS_IMAGE_EDIT_HOST": "0.0.0.0"})
    with pytest.raises(ValueError):
        Settings(host="192.0.2.10")
    assert Settings(host="localhost").host == "localhost"
    assert Settings(host="::1").host == "::1"


@pytest.mark.skipif(
    os.environ.get("TAOS_IMAGE_EDIT_REAL_MODEL") != "1",
    reason="real-model test is opt-in (TAOS_IMAGE_EDIT_REAL_MODEL=1); skipped in CI",
)
def test_inpaint_with_real_lama_model(tmp_path):
    from image_edit.engine import build_engine

    settings = Settings.from_env()
    engine = build_engine(settings)
    pixels, mask = image_and_mask(256, 256)
    result = engine.inpaint(pixels, mask)
    assert result.shape == pixels.shape
    outside = mask < 128
    assert np.array_equal(result[outside], pixels[outside])
    # The erased region must actually change (LaMa fills it in).
    assert not np.array_equal(result[~outside], pixels[~outside])

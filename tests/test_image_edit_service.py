"""Tests for the standalone image-edit service (services/image-edit).

taOS #4491 part 1: the CPU-only erase service that will replace the
archived IOPaint back end. The service ships with its own venv in
production; these tests import it in-process and drive it through its
real FastAPI app with a fake ONNX session, so they run in CI with no
model download and no onnxruntime install (the engine imports
onnxruntime lazily, only when a real session is created).

The one real-model test at the bottom is opt-in: it is skipped unless
TAOS_IMAGE_EDIT_REAL_MODEL=1, so CI never downloads the 208 MB weights.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import os
import sys
import threading
import urllib.error
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

SERVICE_DIR = Path(__file__).resolve().parent.parent / "services" / "image-edit"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from image_edit import weights as weights_mod  # noqa: E402
from image_edit.app import InferenceGate, _ServiceBusyError, create_app  # noqa: E402
from image_edit.config import Settings  # noqa: E402
from image_edit import engine as engine_mod  # noqa: E402
from image_edit.engine import LamaEngine, _to_model_mask  # noqa: E402


class FakeSession:
    """Stands in for the ONNX session.

    Fills the masked region of the 512x512 crop with pure green and
    returns the rest untouched, so tests can see exactly which pixels
    the engine pastes back into the original image. Like the real
    Carve LaMa export, it takes the image in 0..1 and returns pixels
    in 0..255.
    """

    input_names = ("image", "mask")

    def run(self, feeds):
        image = feeds["image"].copy() * 255.0
        masked = feeds["mask"][0, 0] > 0.5
        image[0, 0][masked] = 0.0
        image[0, 1][masked] = 255.0
        image[0, 2][masked] = 0.0
        return [image]


def _png_bytes(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(model_dir=tmp_path / "models", threads=2)
    values.update(overrides)
    return Settings(**values)


def _client(tmp_path: Path, **overrides) -> TestClient:
    settings = _settings(tmp_path, **overrides)
    engine = LamaEngine(session_factory=lambda: FakeSession())
    return TestClient(create_app(settings=settings, engine=engine))


def _image_and_mask(width=200, height=160):
    """A deterministic test image and a mask over its centre quarter."""
    rng = np.random.default_rng(4491)
    pixels = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    mask = np.zeros((height, width), dtype=np.uint8)
    mask[height // 4 : 3 * height // 4, width // 4 : 3 * width // 4] = 255
    return pixels, mask


# ---------------------------------------------------------------------------
# /health and /v1/models
# ---------------------------------------------------------------------------


def test_health_reports_service_state(tmp_path):
    client = _client(tmp_path)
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
    client = _client(tmp_path)
    resp = client.get("/v1/models")
    assert resp.status_code == 200
    models = resp.json()["models"]
    assert len(models) == 1
    model = models[0]
    assert model["id"] == "lama"
    assert model["op"] == "inpaint"
    # Carve/LaMa-ONNX model card, re-checked when the weights were pinned.
    assert model["license"] == "Apache-2.0"
    assert model["license_class"] == "permissive"
    assert model["device"] == "cpu"
    assert model["loaded"] is False


# ---------------------------------------------------------------------------
# POST /v1/inpaint validation
# ---------------------------------------------------------------------------


def test_inpaint_rejects_undecodable_image(tmp_path):
    client = _client(tmp_path)
    _, mask = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={"image": _b64(b"this is not an image"), "mask": _b64(_png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_inpaint_rejects_invalid_base64(tmp_path):
    client = _client(tmp_path)
    _, mask = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={"image": "!!!", "mask": _b64(_png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 400
    assert "base64" in resp.json()["error"]


def test_inpaint_rejects_undecodable_mask(tmp_path):
    client = _client(tmp_path)
    pixels, _ = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={"image": _b64(_png_bytes(Image.fromarray(pixels))), "mask": _b64(b"not a png")},
    )
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_inpaint_rejects_mask_of_another_size(tmp_path):
    client = _client(tmp_path)
    pixels, _ = _image_and_mask()
    wrong_mask = np.zeros((80, 100), dtype=np.uint8)
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(_png_bytes(Image.fromarray(wrong_mask))),
        },
    )
    assert resp.status_code == 400
    assert "mask" in resp.json()["error"]


def test_inpaint_rejects_missing_fields(tmp_path):
    client = _client(tmp_path)
    resp = client.post("/v1/inpaint", json={"image": _b64(b"x")})
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_inpaint_rejects_oversized_upload(tmp_path):
    client = _client(tmp_path, max_upload_bytes=64)
    pixels, mask = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(_png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 413
    assert "error" in resp.json()


def test_inpaint_rejects_image_over_dimension_limit(tmp_path):
    client = _client(tmp_path, max_dimension=100)
    pixels, mask = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(_png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 413
    assert "error" in resp.json()


# ---------------------------------------------------------------------------
# POST /v1/inpaint behaviour (fake session)
# ---------------------------------------------------------------------------


def test_inpaint_keeps_pixels_outside_mask_unchanged(tmp_path):
    client = _client(tmp_path)
    pixels, mask = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(_png_bytes(Image.fromarray(mask))),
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
    client = _client(tmp_path)
    pixels, _ = _image_and_mask()
    empty_mask = np.zeros(pixels.shape[:2], dtype=np.uint8)
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(_png_bytes(Image.fromarray(empty_mask))),
        },
    )
    assert resp.status_code == 200
    result = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGB"))
    assert np.array_equal(result, pixels)


def test_inpaint_accepts_data_uri_payloads(tmp_path):
    client = _client(tmp_path)
    pixels, mask = _image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": "data:image/png;base64," + _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": "data:image/png;base64," + _b64(_png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Weights pinning: hash verification and resumable download
# ---------------------------------------------------------------------------


def test_verify_file_compares_sha256(tmp_path):
    blob = tmp_path / "weights.onnx"
    blob.write_bytes(b"fake weights")
    digest = hashlib.sha256(b"fake weights").hexdigest()
    assert weights_mod.verify_file(blob, digest) is True
    assert weights_mod.verify_file(blob, "0" * 64) is False
    assert weights_mod.verify_file(tmp_path / "absent.onnx", digest) is False


class _FakeResponse:
    """Minimal stand-in for the object urllib.request.urlopen returns."""

    def __init__(self, data: bytes, status: int = 200):
        self._data = data
        self.status = status
        self.headers = {}

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk, self._data = self._data, b""
            return chunk
        chunk, self._data = self._data[:size], self._data[size:]
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _tiny_weights(tmp_path: Path, monkeypatch, content: bytes) -> Settings:
    digest = hashlib.sha256(content).hexdigest()
    monkeypatch.setattr(
        weights_mod,
        "LAMA",
        weights_mod.WeightsFile(
            filename="tiny.onnx",
            url="https://example.invalid/tiny.onnx",
            sha256=digest,
            size=len(content),
            license="Apache-2.0",
            license_class="permissive",
        ),
    )
    return _settings(tmp_path)


def test_ensure_weights_downloads_and_verifies(tmp_path, monkeypatch):
    content = b"tiny fake onnx weights" * 16
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    monkeypatch.setattr(
        weights_mod.urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(content)
    )
    path = weights_mod.ensure_weights(settings)
    assert path.read_bytes() == content


def test_ensure_weights_resumes_partial_download(tmp_path, monkeypatch):
    content = bytes(range(256)) * 8
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    seen_ranges = []

    def fake_urlopen(req, timeout=None):
        range_header = req.headers.get("Range")
        seen_ranges.append(range_header)
        start = int(range_header.split("=")[1].split("-")[0]) if range_header else 0
        return _FakeResponse(content[start:], status=206 if start else 200)

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", fake_urlopen)
    partial = settings.model_dir / "tiny.onnx.part"
    partial.parent.mkdir(parents=True, exist_ok=True)
    partial.write_bytes(content[:100])
    path = weights_mod.ensure_weights(settings)
    assert seen_ranges == ["bytes=100-"]
    assert path.read_bytes() == content


def test_ensure_weights_rejects_hash_mismatch(tmp_path, monkeypatch):
    settings = _tiny_weights(tmp_path, monkeypatch, b"the real weights")
    monkeypatch.setattr(
        weights_mod.urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse(b"corrupted bytes")
    )
    with pytest.raises(weights_mod.WeightsError):
        weights_mod.ensure_weights(settings)
    # A corrupt download must never be left where a load would find it.
    assert not (settings.model_dir / "tiny.onnx").exists()


def test_ensure_weights_uses_verified_file_without_downloading(tmp_path, monkeypatch):
    content = b"already here"
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    target = settings.model_dir / "tiny.onnx"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)

    def forbidden_urlopen(req, timeout=None):
        raise AssertionError("download attempted despite a verified local file")

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", forbidden_urlopen)
    assert weights_mod.ensure_weights(settings) == target



# ---------------------------------------------------------------------------
# Review fixes (#4975): admission, alpha, threading, queueing, config
# ---------------------------------------------------------------------------


def _png_header_only(data: bytes) -> bytes:
    """A PNG cut off inside IDAT: size is readable, pixels are not."""
    return data[:41]


def test_inpaint_rejects_oversized_dimensions_before_loading_pixels(tmp_path):
    client = _client(tmp_path, max_dimension=100)
    pixels, mask = _image_and_mask()
    truncated = _png_header_only(_png_bytes(Image.fromarray(pixels)))
    # Sanity: the header alone still reports the real dimensions.
    assert Image.open(io.BytesIO(truncated)).size == (200, 160)
    resp = client.post(
        "/v1/inpaint",
        json={"image": _b64(truncated), "mask": _b64(_png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 413
    assert "dimensions exceed" in resp.json()["error"]


def test_inpaint_rejects_mismatched_mask_before_loading_mask_pixels(tmp_path):
    client = _client(tmp_path)
    pixels, _ = _image_and_mask(50, 50)
    wrong_mask = np.zeros((160, 200), dtype=np.uint8)
    truncated_mask = _png_header_only(_png_bytes(Image.fromarray(wrong_mask)))
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(truncated_mask),
        },
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "mask size 200x160 does not match image size 50x50"


def test_inpaint_rejects_oversized_body_before_json_parsing(tmp_path):
    client = _client(tmp_path, max_upload_bytes=1024)
    pixels, mask = _image_and_mask(20, 20)
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(pixels))),
            "mask": _b64(_png_bytes(Image.fromarray(mask))),
            "unused": "x" * 30000,
        },
    )
    assert resp.status_code == 413
    assert "request body" in resp.json()["error"]


def test_inpaint_preserves_rgba_alpha_end_to_end(tmp_path):
    client = _client(tmp_path)
    rng = np.random.default_rng(760)
    rgb = rng.integers(0, 256, size=(60, 80, 3), dtype=np.uint8)
    alpha = np.tile(np.linspace(0, 255, 80, dtype=np.uint8), (60, 1))
    rgba = np.dstack([rgb, alpha])
    mask = np.zeros((60, 80), dtype=np.uint8)
    mask[20:40, 30:50] = 255
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": _b64(_png_bytes(Image.fromarray(rgba, mode="RGBA"))),
            "mask": _b64(_png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 200
    result_image = Image.open(io.BytesIO(resp.content))
    assert result_image.mode == "RGBA"
    result = np.asarray(result_image)
    # Alpha is restored exactly, inside and outside the mask; RGB outside
    # the mask is untouched.
    assert np.array_equal(result[:, :, 3], alpha)
    outside = mask < 128
    assert np.array_equal(result[:, :, :3][outside], rgb[outside])


def test_inpaint_preserves_palette_transparency(tmp_path):
    client = _client(tmp_path)
    indices = np.zeros((30, 40), dtype=np.uint8)
    indices[:, 20:] = 1
    image = Image.fromarray(indices, mode="P")
    palette = [0, 0, 0, 220, 30, 30] + [0, 0, 0] * 254
    image.putpalette(palette)
    image.info["transparency"] = 0
    mask = np.zeros((30, 40), dtype=np.uint8)
    resp = client.post(
        "/v1/inpaint",
        json={"image": _b64(_png_bytes(image)), "mask": _b64(_png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 200
    result = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGBA"))
    assert np.all(result[:, :20, 3] == 0)
    assert np.all(result[:, 20:, 3] == 255)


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
    pixels, mask = _image_and_mask(40, 40)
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
    settings = _settings(tmp_path)
    engine = LamaEngine(session_factory=lambda: session)
    app = create_app(settings=settings, engine=engine)
    pixels, mask = _image_and_mask(40, 40)
    payload = {
        "image": _b64(_png_bytes(Image.fromarray(pixels))),
        "mask": _b64(_png_bytes(Image.fromarray(mask))),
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
    """Jay's handoff case on #4975: one running, one waiting; release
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
        _settings(tmp_path, **overrides)


def test_weights_url_is_pinned_to_a_commit_id():
    assert "/resolve/main/" not in weights_mod.LAMA.url
    assert "c3c0c9e468934d62e79c329e35d82dd09ff8c444" in weights_mod.LAMA.url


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


def test_ensure_weights_recovers_a_completed_part_file(tmp_path, monkeypatch):
    content = b"completed before the crash" * 8
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    part = settings.model_dir / "tiny.onnx.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(content)

    def forbidden_urlopen(req, timeout=None):
        raise AssertionError("download attempted despite a complete .part file")

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", forbidden_urlopen)
    path = weights_mod.ensure_weights(settings)
    assert path.read_bytes() == content
    assert not part.exists()


def test_ensure_weights_restarts_after_a_416_for_a_stale_part(tmp_path, monkeypatch):
    content = b"the real weights"
    settings = _tiny_weights(tmp_path, monkeypatch, content)
    part = settings.model_dir / "tiny.onnx.part"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(b"stale")
    calls = []

    def fake_urlopen(req, timeout=None):
        calls.append(req.headers.get("Range"))
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                url="https://example.invalid/tiny.onnx",
                code=416,
                msg="range not satisfiable",
                hdrs=None,
                fp=None,
            )
        return _FakeResponse(content)

    monkeypatch.setattr(weights_mod.urllib.request, "urlopen", fake_urlopen)
    path = weights_mod.ensure_weights(settings)
    assert path.read_bytes() == content
    assert calls == ["bytes=5-", None]


# ---------------------------------------------------------------------------
# Real model (opt-in; skipped in CI)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    os.environ.get("TAOS_IMAGE_EDIT_REAL_MODEL") != "1",
    reason="real-model test is opt-in (TAOS_IMAGE_EDIT_REAL_MODEL=1); skipped in CI",
)
def test_inpaint_with_real_lama_model(tmp_path):
    from image_edit.engine import build_engine

    settings = Settings.from_env()
    engine = build_engine(settings)
    pixels, mask = _image_and_mask(256, 256)
    result = engine.inpaint(pixels, mask)
    assert result.shape == pixels.shape
    outside = mask < 128
    assert np.array_equal(result[outside], pixels[outside])
    # The erased region must actually change (LaMa fills it in).
    assert not np.array_equal(result[~outside], pixels[~outside])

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

import base64
import hashlib
import io
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

SERVICE_DIR = Path(__file__).resolve().parent.parent / "services" / "image-edit"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from image_edit import weights as weights_mod  # noqa: E402
from image_edit.app import create_app  # noqa: E402
from image_edit.config import Settings  # noqa: E402
from image_edit.engine import LamaEngine  # noqa: E402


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

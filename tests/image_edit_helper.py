"""Shared pieces for the image-edit service tests (services/image-edit).

The service ships with its own venv in production; the tests import it
in-process and drive its real FastAPI app with a fake ONNX session, so they
run in CI with no model download and no onnxruntime install (the engine
imports onnxruntime lazily, only when a real session is created).
"""

from __future__ import annotations

import base64
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SERVICE_DIR = Path(__file__).resolve().parent.parent / "services" / "image-edit"
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

from fastapi.testclient import TestClient  # noqa: E402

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


def png_bytes(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(model_dir=tmp_path / "models", threads=2)
    values.update(overrides)
    return Settings(**values)


def make_client(tmp_path: Path, **overrides) -> TestClient:
    settings = make_settings(tmp_path, **overrides)
    engine = LamaEngine(session_factory=lambda: FakeSession())
    return TestClient(create_app(settings=settings, engine=engine))


def image_and_mask(width=200, height=160):
    """A deterministic test image and a mask over its centre quarter."""
    rng = np.random.default_rng(4491)
    pixels = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    mask = np.zeros((height, width), dtype=np.uint8)
    mask[height // 4 : 3 * height // 4, width // 4 : 3 * width // 4] = 255
    return pixels, mask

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


class FakeU2netSession:
    """Stands in for the U2-Net ONNX session.

    The real model takes a standardised (1, 3, 320, 320) tensor and
    returns seven maps, the first of which is the saliency map the
    engine reads. The fake derives its map from the standardised red
    channel: positive (brighter than the ImageNet mean) is subject,
    negative is background, so a red-on-black test image separates
    cleanly. The six side outputs are zeros, as the engine ignores
    them.
    """

    input_names = ("input.1",)

    def run(self, feeds):
        feed = feeds[self.input_names[0]]
        mask = (feed[0, 0] > 0).astype(np.float32)[None, None]
        return [mask] + [np.zeros_like(mask) for _ in range(6)]


def make_removebg_client(tmp_path: Path, **overrides) -> TestClient:
    from image_edit.removebg import RemoveBgEngine

    settings = make_settings(tmp_path, **overrides)
    engine = LamaEngine(session_factory=lambda: FakeSession())
    removebg = RemoveBgEngine(session_factory=lambda: FakeU2netSession())
    return TestClient(create_app(settings=settings, engine=engine, removebg_engine=removebg))


def subject_image(width=64, height=48):
    """Left half pure red (the subject), right half black (background)."""
    pixels = np.zeros((height, width, 3), dtype=np.uint8)
    pixels[:, : width // 2] = (255, 0, 0)
    return pixels


def image_and_mask(width=200, height=160):
    """A deterministic test image and a mask over its centre quarter."""
    rng = np.random.default_rng(4491)
    pixels = rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    mask = np.zeros((height, width), dtype=np.uint8)
    mask[height // 4 : 3 * height // 4, width // 4 : 3 * width // 4] = 255
    return pixels, mask




class FakeUpscaleSession:
    """Stand-in for the SRVGGNetCompact session: nearest-neighbour 4x.

    Deterministic and exactly checkable: every input pixel becomes a
    4x4 block of the same value, so the service's tiling and its 2x
    downscale can be asserted pixel for pixel.
    """

    def __init__(self):
        self.calls = 0

    @property
    def input_names(self):
        return ("input",)

    def run(self, feeds):
        self.calls += 1
        arr = np.asarray(feeds["input"], dtype=np.float32)
        return [np.repeat(np.repeat(arr, 4, axis=2), 4, axis=3)]


def make_upscale_client(settings, engine=None, session=None):
    """TestClient with a fake-session upscale engine wired in."""
    from image_edit.upscale import UpscaleEngine

    session = session or FakeUpscaleSession()
    engine = engine or UpscaleEngine(session_factory=lambda: session)
    app = create_app(settings, upscale_engine=engine)
    return TestClient(app), session

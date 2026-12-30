"""U2-Net background removal (part 3 of #4491).

U2-Net is a saliency network with a fixed 320x320 input. The engine
resizes the picture to 320x320, standardises it the way the model's
reference pipeline does (per-image max scaling, then the ImageNet
mean/std the weights were trained with), runs the session and reads
the first of its seven outputs as the saliency map. The map is
min-max normalised, resized back to the picture's size and becomes
the result's alpha channel; the RGB channels are the input's,
untouched.

When the input already carries an alpha channel, the result alpha is
the model's map multiplied by it: background removal may take
opacity away, it never adds opacity the input did not have.

onnxruntime is imported lazily inside the real session class, like
the erase engine, so tests can substitute a fake session.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

from . import weights as weights_mod
from .config import Settings
from .engine import EngineError, LazySession, Session

MODEL_INPUT_SIZE = 320
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class _OrtSession:
    """The real session: an onnxruntime InferenceSession, CPU only."""

    def __init__(self, model_path: Path, threads: int):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self._session = ort.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        names = [entry.name for entry in self._session.get_inputs()]
        if not names:
            raise EngineError("U2-Net model exposes no inputs, expected one image input")
        self.input_names = (names[0],)

    def run(self, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        return self._session.run(None, feeds)


def build_removebg_engine(settings: Settings) -> "RemoveBgEngine":
    """The production engine: verified weights + a real ONNX session."""

    def factory() -> Session:
        path = weights_mod.ensure_weights(settings, weights_mod.U2NET)
        return _OrtSession(path, settings.threads)

    return RemoveBgEngine(
        session_factory=factory, unload_after_seconds=settings.unload_after_seconds
    )


class RemoveBgEngine:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        unload_after_seconds: float = 0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._sessions = LazySession(
            session_factory,
            model_label="U2-Net",
            unload_after_seconds=unload_after_seconds,
            clock=clock,
        )

    @property
    def loaded(self) -> bool:
        return self._sessions.loaded

    def unload_if_idle(self) -> bool:
        return self._sessions.unload_if_idle()

    def remove_background(
        self, image: np.ndarray, alpha: np.ndarray | None
    ) -> tuple[np.ndarray, np.ndarray]:
        """Split an RGB image into (RGB, alpha) with the background removed.

        image: uint8 array (H, W, 3). alpha: the input's own alpha as a
        uint8 (H, W) array, or None for an opaque input. Returns the
        image unchanged plus a new uint8 alpha array: the model's
        subject map, multiplied by the input alpha when there is one.
        """
        session = self._sessions.get()
        feed = _to_model_image(image)
        try:
            output = session.run({session.input_names[0]: feed})[0]
        except Exception as exc:
            raise EngineError(f"U2-Net inference failed: {exc}") from exc
        subject = _from_model_mask(output, (image.shape[1], image.shape[0]))
        if alpha is not None:
            subject = (
                subject.astype(np.uint16) * alpha.astype(np.uint16) // 255
            ).astype(np.uint8)
        return image.copy(), subject


def _to_model_image(image: np.ndarray) -> np.ndarray:
    """Resize to the model's 320x320 and standardise.

    The reference pipeline scales by the image's own maximum (so the
    brightest pixel is 1.0) before applying the training mean/std; a
    completely black image scales by 1 instead of dividing by zero.
    """
    resized = Image.fromarray(image).resize(
        (MODEL_INPUT_SIZE, MODEL_INPUT_SIZE), Image.LANCZOS
    )
    array = np.asarray(resized).astype(np.float32)
    peak = float(array.max()) if array.size else 0.0
    array = array / peak if peak > 0 else array
    array = (array - _MEAN) / _STD
    return array.transpose(2, 0, 1)[None].astype(np.float32)


def _from_model_mask(output: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Model output (1, 1, 320, 320) float -> uint8 alpha at (width, height).

    The raw saliency values are min-max normalised (a flat map -- the
    model found nothing salient -- normalises to all zeros rather
    than dividing by a zero range), then resized to the picture.
    """
    array = np.asarray(output, dtype=np.float32)
    if array.ndim == 4:
        array = array[0, 0]
    low, high = float(array.min()), float(array.max())
    if high > low:
        array = (array - low) / (high - low)
    else:
        array = np.zeros_like(array)
    mask = Image.fromarray((array * 255).round().astype(np.uint8))
    mask = mask.resize(size, Image.LANCZOS)
    return np.asarray(mask)

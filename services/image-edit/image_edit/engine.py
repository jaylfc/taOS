"""LaMa erase engine: crop, run, paste back.

LaMa is a fixed 512x512 network. For each request the engine crops
around the mask's bounding box (with context padding), pads the crop
to a square, resizes it to 512x512, runs the ONNX session and pastes
the result back into the original image -- but only into masked
pixels, so everything outside the mask comes back unchanged.

onnxruntime is imported lazily inside the real session class, so
importing this module (and testing it with a fake session) needs
nothing beyond numpy and Pillow.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import numpy as np
from PIL import Image

from . import weights as weights_mod
from .config import Settings

# tsk-duiuws: recent onnxruntime releases (seen with 1.32.0 on Linux, the
# version pinned in requirements.txt) open an HTTPS connection to their maker
# as soon as a model is loaded, unless ORT_DISABLE_TELEMETRY=1 is set before the
# library starts. Set it here, at module import, before the lazy
# ``import onnxruntime`` in _OrtSession. setdefault, so a value the user set (a
# 0 to keep telemetry on, or an explicit 1) stays untouched.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

MODEL_INPUT_SIZE = 512
_CONTEXT_MIN_PX = 32


class EngineError(RuntimeError):
    """Raised when the model cannot run (weights, session, inference)."""


class Session(Protocol):
    """What the engine needs from an inference session.

    Mirrors the slice of onnxruntime's InferenceSession the engine
    uses, so tests can substitute a fake without onnxruntime.
    """

    input_names: tuple[str, ...]

    def run(self, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        ...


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
        if len(names) < 2:
            raise EngineError(f"LaMa model exposes {len(names)} inputs, expected image + mask")
        self.input_names = (names[0], names[1])

    def run(self, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        return self._session.run(None, feeds)


class LazySession:
    """A lazily loaded session that gives its memory back when idle.

    Every engine holds its session through one of these (part 3 of
    #4491): the session is created on first use, and once it has been
    idle for ``unload_after_seconds`` the holder drops it, so a small
    host does not hold every model's memory at once. Dropping is only
    dropping the holder's reference -- a request already running keeps
    its own reference and finishes normally. A non-positive idle
    period disables unloading.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        model_label: str,
        unload_after_seconds: float = 0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._session_factory = session_factory
        self._model_label = model_label
        self._unload_after_seconds = float(unload_after_seconds)
        self._clock = clock
        self._session: Session | None = None
        self._lock = threading.Lock()
        self._last_used = 0.0

    @property
    def loaded(self) -> bool:
        return self._session is not None

    def get(self) -> Session:
        # The reference and the timestamp are taken under the lock:
        # the idle reaper clears _session under the same lock, and a
        # caller must never be handed None (or a just-unloaded
        # session) by a race with it. A request that holds the
        # returned reference is unaffected by a later unload.
        with self._lock:
            if self._session is None:
                try:
                    self._session = self._session_factory()
                except EngineError:
                    raise
                except Exception as exc:
                    raise EngineError(
                        f"could not load the {self._model_label} model: {exc}"
                    ) from exc
            session = self._session
            self._last_used = self._clock()
            return session

    def unload_if_idle(self) -> bool:
        """Drop the session if it has been idle past the configured
        period. Returns True when a session was dropped."""
        if self._session is None or self._unload_after_seconds <= 0:
            return False
        if self._clock() - self._last_used < self._unload_after_seconds:
            return False
        with self._lock:
            if self._session is None:
                return False
            if self._clock() - self._last_used < self._unload_after_seconds:
                return False
            self._session = None
            return True


def build_engine(settings: Settings) -> "LamaEngine":
    """The production engine: verified weights + a real ONNX session."""

    def factory() -> Session:
        path = weights_mod.ensure_weights(settings)
        return _OrtSession(path, settings.threads)

    return LamaEngine(
        session_factory=factory, unload_after_seconds=settings.unload_after_seconds
    )


class LamaEngine:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        unload_after_seconds: float = 0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._sessions = LazySession(
            session_factory,
            model_label="LaMa",
            unload_after_seconds=unload_after_seconds,
            clock=clock,
        )

    @property
    def loaded(self) -> bool:
        return self._sessions.loaded

    def unload_if_idle(self) -> bool:
        return self._sessions.unload_if_idle()

    def _load_session(self) -> Session:
        return self._sessions.get()

    def inpaint(self, image: np.ndarray, mask: np.ndarray) -> np.ndarray:
        """Erase the masked region of an RGB image.

        image: uint8 array (H, W, 3). mask: uint8 array (H, W), where
        values >= 128 mark the region to erase. Returns a new uint8
        (H, W, 3) array; pixels outside the mask are copied untouched.
        """
        binary = mask >= 128
        if not binary.any():
            return image.copy()
        session = self._load_session()

        # Axis reductions find the same bounding box without
        # allocating two coordinate arrays proportional to the number
        # of masked pixels (a fully masked 8192x8192 image would
        # otherwise allocate ~1 GiB of coordinates here).
        occupied_rows = np.flatnonzero(binary.any(axis=1))
        occupied_cols = np.flatnonzero(binary.any(axis=0))
        y0, y1 = int(occupied_rows[0]), int(occupied_rows[-1]) + 1
        x0, x1 = int(occupied_cols[0]), int(occupied_cols[-1]) + 1
        # Context around the hole helps LaMa judge what belongs there;
        # half the hole's size again, with a floor, clamped to the image.
        pad = max(_CONTEXT_MIN_PX, max(y1 - y0, x1 - x0) // 2)
        cy0, cy1 = max(0, y0 - pad), min(image.shape[0], y1 + pad)
        cx0, cx1 = max(0, x0 - pad), min(image.shape[1], x1 + pad)
        crop_image = image[cy0:cy1, cx0:cx1]
        crop_mask = binary[cy0:cy1, cx0:cx1]

        square_image, square_mask, (pad_top, pad_left) = _pad_to_square(crop_image, crop_mask)
        feeds = {
            session.input_names[0]: _to_model_image(square_image),
            session.input_names[1]: _to_model_mask(square_mask),
        }
        try:
            output = session.run(feeds)[0]
        except Exception as exc:
            raise EngineError(f"LaMa inference failed: {exc}") from exc
        filled = _from_model_image(output)
        filled = _resize(filled, (square_image.shape[1], square_image.shape[0]))
        crop_h, crop_w = crop_image.shape[:2]
        filled = filled[pad_top : pad_top + crop_h, pad_left : pad_left + crop_w]

        result = image.copy()
        region = result[cy0:cy1, cx0:cx1]
        region[crop_mask] = filled[crop_mask]
        result[cy0:cy1, cx0:cx1] = region
        return result


def _pad_to_square(image: np.ndarray, mask: np.ndarray):
    """Edge-pad image (zero-pad mask) to a square; return the pad offsets."""
    height, width = mask.shape
    side = max(height, width)
    pad_top = (side - height) // 2
    pad_left = (side - width) // 2
    if side == height == width:
        return image, mask, (0, 0)
    square_image = np.pad(
        image,
        ((pad_top, side - height - pad_top), (pad_left, side - width - pad_left), (0, 0)),
        mode="edge",
    )
    square_mask = np.pad(
        mask,
        ((pad_top, side - height - pad_top), (pad_left, side - width - pad_left)),
        mode="constant",
    )
    return square_image, square_mask, (pad_top, pad_left)


def _resize(array: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Resize an (H, W, 3) uint8 array to (width, height) = size."""
    return np.asarray(Image.fromarray(array).resize(size, Image.BILINEAR))


def _to_model_image(square: np.ndarray) -> np.ndarray:
    resized = _resize(square, (MODEL_INPUT_SIZE, MODEL_INPUT_SIZE))
    return (resized.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]


def _to_model_mask(square_mask: np.ndarray) -> np.ndarray:
    """Resize the mask to the model's 512x512 by coverage.

    A BOX (area) reduction marks an output cell when ANY source pixel
    in it is masked, so a 1-2 px stroke survives the downscale.
    NEAREST sampling could step over such a stroke entirely and the
    model would treat those pixels as known content.
    """
    mask_image = Image.fromarray((square_mask * 255).astype(np.uint8))
    coverage = mask_image.resize((MODEL_INPUT_SIZE, MODEL_INPUT_SIZE), Image.BOX)
    return (np.asarray(coverage) > 0).astype(np.float32)[None, None]


def _from_model_image(output: np.ndarray) -> np.ndarray:
    """Model output (1, 3, 512, 512) float -> uint8 (512, 512, 3).

    The Carve export takes its image input in 0..1 but returns pixels
    in 0..255 (verified against the pinned artifact on 2026-12-23:
    with a 0..1 input, the output reproduces the input x 255 exactly
    on unmasked pixels). So the output is clipped, not rescaled.
    """
    array = np.asarray(output, dtype=np.float32)
    if array.ndim == 4:
        array = array[0]
    array = array.transpose(1, 2, 0)
    return np.clip(array, 0, 255).round().astype(np.uint8)

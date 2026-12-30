"""Upscaling: realesr-general-x4v3 (SRVGGNetCompact) via ONNX Runtime.

The model is a fixed 4x network with dynamic input dimensions,
exported from the official Real-ESRGAN release weights by the pinned
build step in tools/export_realesr_onnx.py and bundled with the
service (weights.py). A 2x result is the 4x output halved with a
Lanczos downscale — the same shape of result the IOPaint plugin's
outscale produces from this model family.

Large inputs run in tiles: the model is fully convolutional, so each
tile is computed with a margin of context and only its core is kept.
The margin is the network's receptive-field radius (34 stacked 3x3
convolutions), so a tiled run sees everything a full-frame run sees
and the two agree exactly. Tiling bounds the work to one tile at a
time, and a 2x request is downscaled tile by tile into a 2x buffer —
the full 4x intermediate is never assembled for it. The service
refuses results over the configured limit before this engine is ever
called (app.py), so tiling is about bounded memory, not about
accepting unbounded work.

onnxruntime is imported lazily inside the real session class, like
the other engines, so tests can substitute a fake session.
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

_TILE_CORE = 256
# The network stacks 34 3x3 convolutions, so an output pixel depends
# on input pixels up to 34 px away. A smaller margin still measured
# within one uint8 level of the full-frame result on photo-like
# content, but the full radius costs little and makes tiled output
# identical to full-frame output by construction.
_TILE_CONTEXT = 34
_TILE_THRESHOLD = 384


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
            raise EngineError("upscale model exposes no inputs, expected one image input")
        self.input_names = (names[0],)

    def run(self, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        return self._session.run(None, feeds)


def build_upscale_engine(settings: Settings) -> "UpscaleEngine":
    """The production engine: verified weights + a real ONNX session."""

    def factory() -> Session:
        path = weights_mod.ensure_weights(settings, weights_mod.REALESR)
        return _OrtSession(path, settings.threads)

    return UpscaleEngine(
        session_factory=factory, unload_after_seconds=settings.unload_after_seconds
    )


class UpscaleEngine:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        unload_after_seconds: float = 0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._sessions = LazySession(
            session_factory,
            model_label="Real-ESRGAN",
            unload_after_seconds=unload_after_seconds,
            clock=clock,
        )

    @property
    def loaded(self) -> bool:
        return self._sessions.loaded

    def unload_if_idle(self) -> bool:
        return self._sessions.unload_if_idle()

    def upscale(self, image: np.ndarray, scale: int) -> np.ndarray:
        """Return `image` (H x W x 3 uint8) upscaled by `scale` (2 or 4)."""
        if scale not in (2, 4):
            raise ValueError(f"scale must be 2 or 4, got {scale!r}")
        session = self._sessions.get()
        try:
            if max(image.shape[0], image.shape[1]) > _TILE_THRESHOLD:
                if scale == 2:
                    return _run_tiled_half(session, image)
                return _run_tiled(session, image)
            result = _run_full(session, image)
        except EngineError:
            raise
        except Exception as exc:
            raise EngineError(f"Real-ESRGAN inference failed: {exc}") from exc
        if scale == 2:
            height, width = result.shape[0] // 2, result.shape[1] // 2
            result = np.asarray(
                Image.fromarray(result).resize((width, height), Image.LANCZOS)
            )
        return result


def _run_full(session: Session, image: np.ndarray) -> np.ndarray:
    feed = np.ascontiguousarray(
        image.transpose(2, 0, 1)[np.newaxis].astype(np.float32) / 255.0
    )
    output = session.run({session.input_names[0]: feed})[0]
    result = np.clip(np.asarray(output, dtype=np.float32)[0].transpose(1, 2, 0), 0.0, 1.0)
    return np.rint(result * 255.0).astype(np.uint8)


def _downscale_half(array: np.ndarray) -> np.ndarray:
    height, width = array.shape[0] // 2, array.shape[1] // 2
    return np.asarray(Image.fromarray(array).resize((width, height), Image.LANCZOS))


def _run_tiled_half(session: Session, image: np.ndarray) -> np.ndarray:
    """The 2x result, assembled tile by tile at 2x size.

    Each tile's 4x output is downscaled before its core is copied
    into the result, so a large photo's 4x intermediate never exists
    whole. The tile carries the full context margin into the
    downscale, so the Lanczos support across tile boundaries is the
    same pixels a full-frame downscale would read.
    """
    height, width = image.shape[0], image.shape[1]
    result = np.empty((height * 2, width * 2, 3), dtype=np.uint8)
    for y0 in range(0, height, _TILE_CORE):
        for x0 in range(0, width, _TILE_CORE):
            cy0 = max(0, y0 - _TILE_CONTEXT)
            cx0 = max(0, x0 - _TILE_CONTEXT)
            cy1 = min(height, y0 + _TILE_CORE + _TILE_CONTEXT)
            cx1 = min(width, x0 + _TILE_CORE + _TILE_CONTEXT)
            tile = _downscale_half(_run_full(session, image[cy0:cy1, cx0:cx1]))
            oy, ox = (y0 - cy0) * 2, (x0 - cx0) * 2
            core_h = min(_TILE_CORE, height - y0) * 2
            core_w = min(_TILE_CORE, width - x0) * 2
            result[y0 * 2 : y0 * 2 + core_h, x0 * 2 : x0 * 2 + core_w] = tile[
                oy : oy + core_h, ox : ox + core_w
            ]
    return result


def _run_tiled(session: Session, image: np.ndarray) -> np.ndarray:
    height, width = image.shape[0], image.shape[1]
    result = np.empty((height * 4, width * 4, 3), dtype=np.uint8)
    for y0 in range(0, height, _TILE_CORE):
        for x0 in range(0, width, _TILE_CORE):
            cy0 = max(0, y0 - _TILE_CONTEXT)
            cx0 = max(0, x0 - _TILE_CONTEXT)
            cy1 = min(height, y0 + _TILE_CORE + _TILE_CONTEXT)
            cx1 = min(width, x0 + _TILE_CORE + _TILE_CONTEXT)
            tile = _run_full(session, image[cy0:cy1, cx0:cx1])
            oy, ox = (y0 - cy0) * 4, (x0 - cx0) * 4
            core_h = min(_TILE_CORE, height - y0) * 4
            core_w = min(_TILE_CORE, width - x0) * 4
            result[y0 * 4 : y0 * 4 + core_h, x0 * 4 : x0 * 4 + core_w] = tile[
                oy : oy + core_h, ox : ox + core_w
            ]
    return result

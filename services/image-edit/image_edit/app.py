"""HTTP surface of the image-edit service.

A clean taOS shape (decided for #4491 -- not IOPaint's internals):

- POST /v1/inpaint    JSON {"image": base64, "mask": base64} -> PNG bytes
- POST /v1/remove-bg  JSON {"image": base64} -> PNG bytes (RGBA)
- GET  /health       liveness plus weights/device state
- GET  /v1/models    the models this service can run, with licences

A model beyond the erase model is listed (in /v1/models and in
/health's model detail) only when its weights are really on disk:
the controller routes an operation to this service from that
listing, so it must never advertise one it cannot serve.

The base64 payloads may carry a data-URI prefix. Errors are JSON
{"error": "..."}: 400 for an undecodable image or a mask that does
not match the image, 413 for uploads or dimensions over the
configured limits, 503 when the model cannot run or too many erase
requests are already waiting.

Admission happens before work: the request body is read through a
byte limit, image dimensions are checked from the header before any
pixels are decoded, and all blocking work (decode, inference, PNG
encoding) runs in a worker thread behind a one-at-a-time gate, so
/health stays live while an erase runs.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import json
import logging
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from PIL import Image
from starlette.concurrency import run_in_threadpool

from . import __version__
from . import weights as weights_mod
from .config import Settings
from .engine import EngineError, LamaEngine, build_engine
from .removebg import RemoveBgEngine, build_removebg_engine
from .upscale import UpscaleEngine, UpscaleTooLargeError, build_upscale_engine, tile_count

logger = logging.getLogger(__name__)


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message})


class _RequestError(Exception):
    """A request failure with the HTTP status it should return."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class _ServiceBusyError(Exception):
    """Too many erase requests are already waiting for the gate."""


class InferenceGate:
    """One erase at a time, with a bounded number of waiters.

    A single inference takes ~1.1 GB and seconds of CPU; running
    several side by side would exhaust the small hosts this service
    targets. Requests beyond ``max_waiting`` waiters are refused with
    503 instead of queueing without bound.
    """

    def __init__(self, max_waiting: int):
        self._lock = asyncio.Lock()
        self._max_waiting = max_waiting
        self._admitted = 0

    @property
    def admitted(self) -> int:
        """Requests admitted: the one running plus those waiting."""
        return self._admitted

    @property
    def waiting(self) -> int:
        # Derived from the single admitted counter: everyone admitted
        # beyond the one running is waiting.
        return max(0, self._admitted - 1)

    @asynccontextmanager
    async def acquire(self):
        # Admission is counted before the first await. Counting only
        # waiters (the old shape) missed the handoff moment: when the
        # running request releases the lock, locked() is briefly false
        # before the woken waiter resumes, so a new request slipped in
        # uncounted and more than max_waiting could end up waiting.
        # One counter for running + waiting closes that gap.
        if self._admitted >= 1 + self._max_waiting:
            raise _ServiceBusyError
        self._admitted += 1
        acquired = False
        try:
            await self._lock.acquire()
            acquired = True
            yield
        finally:
            if acquired:
                self._lock.release()
            self._admitted -= 1


def _decode_base64(value: str, settings: Settings) -> bytes:
    if value.startswith("data:"):
        _, _, value = value.partition(",")
    # Refuse before decoding: an encoded payload longer than the
    # decoded limit allows can never decode to an in-limit payload.
    max_encoded = ((settings.max_upload_bytes + 2) // 3) * 4 + 64
    if len(value) > max_encoded:
        raise _RequestError(413, f"upload exceeds the {settings.max_upload_bytes} byte limit")
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _RequestError(400, "payload is not valid base64") from exc
    if len(data) > settings.max_upload_bytes:
        raise _RequestError(413, f"upload exceeds the {settings.max_upload_bytes} byte limit")
    return data


def _open_image(data: bytes, label: str, settings: Settings) -> Image.Image:
    """Open an image and check its header dimensions, before load().

    Image.open reads only the header; the caller checks size/mismatch
    against the returned .size and only then decodes pixels, so a
    highly compressed bomb is rejected before decompression.
    """
    try:
        image = Image.open(io.BytesIO(data))
    except Exception as exc:
        raise _RequestError(400, f"{label} could not be decoded") from exc
    if (
        image.format == "PNG"
        and image.mode == "L"
        and isinstance(image.info.get("transparency"), int)
    ):
        # Pillow widens 2-bit and 4-bit grey pixels to 0-255 but leaves the
        # transparent grey value (tRNS) as stored, so the two never match.
        # Palette pictures (mode "P") carry a colour index here: never scale it.
        depth = data[24]  # bit depth byte of the PNG header (IHDR)
        if depth in (2, 4):
            top = 2**depth - 1
            image.info["transparency"] = (image.info["transparency"] & top) * (255 // top)
    if label == "image" and max(image.size) > settings.max_dimension:
        raise _RequestError(
            413, f"image dimensions exceed the {settings.max_dimension} px limit"
        )
    return image


def _decode_rgb_and_alpha(image: Image.Image) -> tuple[np.ndarray, np.ndarray | None]:
    """Decode to (RGB array, alpha array or None), preserving alpha.

    Inference runs on RGB pixels, but the input's transparency --
    including palette transparency and a PNG's single transparent
    colour (tRNS) -- is kept aside and restored on the result, so
    pixels outside the mask keep their input alpha.
    """
    has_alpha = image.mode in ("RGBA", "LA") or "transparency" in image.info
    try:
        rgba = image.convert("RGBA")
    except Exception as exc:
        raise _RequestError(400, "image could not be decoded") from exc
    array = np.asarray(rgba)
    alpha = np.array(array[:, :, 3]) if has_alpha else None
    return np.array(array[:, :, :3]), alpha


def _decode_mask(mask_image: Image.Image) -> np.ndarray:
    try:
        return np.asarray(mask_image.convert("L"))
    except Exception as exc:
        raise _RequestError(400, "mask could not be decoded") from exc


def _encode_png(result: np.ndarray, alpha: np.ndarray | None) -> bytes:
    if alpha is not None:
        rgba = np.dstack([result, alpha]).astype(np.uint8)
        image = Image.fromarray(rgba, mode="RGBA")
    else:
        image = Image.fromarray(result)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _process_remove_bg(
    settings: Settings, engine: RemoveBgEngine, image_value: str
) -> bytes:
    """The blocking half of /v1/remove-bg; runs in a worker thread."""
    image_bytes = _decode_base64(image_value, settings)
    image = _open_image(image_bytes, "image", settings)
    rgb, alpha = _decode_rgb_and_alpha(image)
    try:
        result, out_alpha = engine.remove_background(rgb, alpha)
    except EngineError as exc:
        raise _RequestError(503, str(exc)) from exc
    return _encode_png(result, out_alpha)


def _process_upscale(
    settings: Settings, engine: UpscaleEngine, image_value: str, scale: int
) -> bytes:
    """The blocking half of /v1/upscale; runs in a worker thread."""
    image_bytes = _decode_base64(image_value, settings)
    image = _open_image(image_bytes, "image", settings)
    # The result-size refusal happens here, from the header alone:
    # a 4x of a large photo is refused before a single pixel is
    # decoded, let alone upscaled.
    result_w, result_h = image.size[0] * scale, image.size[1] * scale
    if max(result_w, result_h) > settings.max_result_dimension:
        raise _RequestError(
            413,
            f"upscaled image would be {result_w}x{result_h}, over the "
            f"{settings.max_result_dimension} px result limit",
        )
    # The work refusal, likewise from the header alone: the tile
    # count bounds the model's runtime, which the result size does
    # not (a large 2x result can pass the size limit and still run
    # past the controller's timeout). The engine repeats this check
    # before obtaining its session, so no caller can start the model
    # on an over-limit picture.
    tiles = tile_count(image.size[0], image.size[1])
    if tiles > settings.max_upscale_tiles:
        raise _RequestError(
            413,
            "this picture is too large to upscale on this machine: "
            f"{image.size[0]}x{image.size[1]} needs {tiles} tiles, "
            f"over the {settings.max_upscale_tiles} tile limit",
        )
    rgb, alpha = _decode_rgb_and_alpha(image)
    try:
        result = engine.upscale(rgb, scale)
    except UpscaleTooLargeError as exc:
        raise _RequestError(413, str(exc)) from exc
    except EngineError as exc:
        raise _RequestError(503, str(exc)) from exc
    if alpha is not None:
        alpha = np.asarray(
            Image.fromarray(alpha, mode="L").resize(
                (result.shape[1], result.shape[0]), Image.LANCZOS
            )
        )
    return _encode_png(result, alpha)


def _process_inpaint(
    settings: Settings, engine: LamaEngine, image_value: str, mask_value: str
) -> bytes:
    """The blocking half of /v1/inpaint; runs in a worker thread."""
    image_bytes = _decode_base64(image_value, settings)
    mask_bytes = _decode_base64(mask_value, settings)
    image = _open_image(image_bytes, "image", settings)
    mask_image = _open_image(mask_bytes, "mask", settings)
    if mask_image.size != image.size:
        raise _RequestError(
            400,
            f"mask size {mask_image.size[0]}x{mask_image.size[1]} does not match "
            f"image size {image.size[0]}x{image.size[1]}",
        )
    rgb, alpha = _decode_rgb_and_alpha(image)
    mask = _decode_mask(mask_image)
    try:
        result = engine.inpaint(rgb, mask)
    except EngineError as exc:
        raise _RequestError(503, str(exc)) from exc
    return _encode_png(result, alpha)


async def _read_body(request: Request, limit: int) -> bytes | None:
    """Read the request body through a byte limit; None if exceeded."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > limit:
                return None
        except ValueError:
            pass
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


# How often the idle reaper looks for sessions to unload. The unload
# decision itself is each engine's, from the configured quiet period.
_REAPER_INTERVAL_SECONDS = 20.0


def _known_models(
    engine: LamaEngine, removebg: RemoveBgEngine, upscale: UpscaleEngine
):
    """Every model this service knows, as (id, weights, engine) triples."""
    return [
        ("lama", weights_mod.LAMA, engine),
        ("u2net", weights_mod.U2NET, removebg),
        ("realesr", weights_mod.REALESR, upscale),
    ]


def create_app(
    settings: Settings | None = None,
    engine: LamaEngine | None = None,
    removebg_engine: RemoveBgEngine | None = None,
    upscale_engine: UpscaleEngine | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = engine or build_engine(settings)
    removebg_engine = removebg_engine or build_removebg_engine(settings)
    upscale_engine = upscale_engine or build_upscale_engine(settings)
    gate = InferenceGate(settings.max_waiting)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        reaper = None
        if settings.unload_after_seconds > 0:
            reaper = asyncio.create_task(_unload_reaper(app))
        try:
            yield
        finally:
            if reaper is not None:
                reaper.cancel()

    app = FastAPI(title="taOS image-edit service", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.removebg_engine = removebg_engine
    app.state.upscale_engine = upscale_engine
    app.state.inference_gate = gate

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "service": "image-edit",
            "version": __version__,
            "device": "cpu",
            "threads": settings.threads,
            "weights_present": weights_mod.weights_present(settings),
            "model_loaded": engine.loaded,
            # Per-model detail, listing a model only when its weights
            # are really on disk (the module docstring has the why).
            "models": {
                model_id: {
                    "weights_present": True,
                    "loaded": model_engine.loaded,
                }
                for model_id, weights, model_engine in _known_models(
                    engine, removebg_engine, upscale_engine
                )
                if weights_mod.weights_present(settings, weights)
            },
        }

    @app.get("/v1/models")
    def models() -> dict:
        lama = weights_mod.LAMA
        entries = [
            {
                "id": "lama",
                "name": "LaMa (big-lama)",
                "op": "inpaint",
                "license": lama.license,
                "license_class": lama.license_class,
                "device": "cpu",
                "loaded": engine.loaded,
                "weights": "present" if weights_mod.weights_present(settings) else "missing",
            }
        ]
        u2net = weights_mod.U2NET
        if weights_mod.weights_present(settings, u2net):
            entries.append(
                {
                    "id": "u2net",
                    "name": "U2-Net",
                    "op": "remove-bg",
                    "license": u2net.license,
                    "license_class": u2net.license_class,
                    "device": "cpu",
                    "loaded": removebg_engine.loaded,
                    "weights": "present",
                }
            )
        realesr = weights_mod.REALESR
        if weights_mod.weights_present(settings, realesr):
            entries.append(
                {
                    "id": "realesr",
                    "name": "Real-ESRGAN (realesr-general-x4v3)",
                    "op": "upscale",
                    "license": realesr.license,
                    "license_class": realesr.license_class,
                    "device": "cpu",
                    "loaded": upscale_engine.loaded,
                    "weights": "present",
                }
            )
        return {"models": entries}

    @app.post("/v1/inpaint")
    async def inpaint(request: Request):
        body = await _read_body(request, settings.request_body_limit)
        if body is None:
            return _error(413, "request body exceeds the size limit")
        try:
            payload = json.loads(body)
        except Exception:
            return _error(400, "request body must be a JSON object with 'image' and 'mask'")
        if not isinstance(payload, dict):
            return _error(400, "request body must be a JSON object with 'image' and 'mask'")
        image_value = payload.get("image")
        mask_value = payload.get("mask")
        if not isinstance(image_value, str) or not isinstance(mask_value, str):
            return _error(400, "'image' and 'mask' are required base64 strings")
        try:
            async with gate.acquire():
                png = await run_in_threadpool(
                    _process_inpaint, settings, engine, image_value, mask_value
                )
        except _ServiceBusyError:
            return _error(
                503,
                "image-edit service is busy: too many erase requests are "
                "already waiting; try again shortly",
            )
        except _RequestError as exc:
            return _error(exc.status, exc.message)
        return Response(content=png, media_type="image/png")

    @app.post("/v1/remove-bg")
    async def remove_bg(request: Request):
        body = await _read_body(request, settings.request_body_limit)
        if body is None:
            return _error(413, "request body exceeds the size limit")
        try:
            payload = json.loads(body)
        except Exception:
            return _error(400, "request body must be a JSON object with 'image'")
        if not isinstance(payload, dict):
            return _error(400, "request body must be a JSON object with 'image'")
        image_value = payload.get("image")
        if not isinstance(image_value, str):
            return _error(400, "'image' is a required base64 string")
        try:
            async with gate.acquire():
                png = await run_in_threadpool(
                    _process_remove_bg, settings, removebg_engine, image_value
                )
        except _ServiceBusyError:
            return _error(
                503,
                "image-edit service is busy: too many background removal "
                "requests are already waiting; try again shortly",
            )
        except _RequestError as exc:
            return _error(exc.status, exc.message)
        return Response(content=png, media_type="image/png")

    @app.post("/v1/upscale")
    async def upscale(request: Request):
        body = await _read_body(request, settings.request_body_limit)
        if body is None:
            return _error(413, "request body exceeds the size limit")
        try:
            payload = json.loads(body)
        except Exception:
            return _error(400, "request body must be a JSON object with 'image'")
        if not isinstance(payload, dict):
            return _error(400, "request body must be a JSON object with 'image'")
        image_value = payload.get("image")
        if not isinstance(image_value, str):
            return _error(400, "'image' is a required base64 string")
        scale = payload.get("scale", 4)
        if isinstance(scale, bool) or not isinstance(scale, int) or scale not in (2, 4):
            return _error(400, "'scale' must be 2 or 4")
        try:
            async with gate.acquire():
                png = await run_in_threadpool(
                    _process_upscale, settings, upscale_engine, image_value, scale
                )
        except _ServiceBusyError:
            return _error(
                503,
                "image-edit service is busy: too many upscale requests "
                "are already waiting; try again shortly",
            )
        except _RequestError as exc:
            return _error(exc.status, exc.message)
        return Response(content=png, media_type="image/png")

    return app


async def _unload_reaper(app: FastAPI) -> None:
    """Periodically ask every engine to give back an idle session.

    The engines decide from the configured quiet period; this loop is
    only the clock that asks. Inference holds its own session
    reference, so unloading never disturbs a request in flight.
    """
    engines = (app.state.engine, app.state.removebg_engine, app.state.upscale_engine)
    while True:
        await asyncio.sleep(_REAPER_INTERVAL_SECONDS)
        for engine in engines:
            try:
                engine.unload_if_idle()
            except Exception:
                logger.exception("idle unload failed")

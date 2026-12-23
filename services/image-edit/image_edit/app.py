"""HTTP surface of the image-edit service.

A clean taOS shape (decided for #4491 -- not IOPaint's internals):

- POST /v1/inpaint  JSON {"image": base64, "mask": base64} -> PNG bytes
- GET  /health       liveness plus weights/device state
- GET  /v1/models    the models this service can run, with licences

The base64 payloads may carry a data-URI prefix. Errors are JSON
{"error": "..."}: 400 for an undecodable image or a mask that does
not match the image, 413 for uploads or dimensions over the
configured limits, 503 when the model cannot run.
"""

from __future__ import annotations

import base64
import binascii
import io

import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from PIL import Image

from . import __version__
from . import weights as weights_mod
from .config import Settings
from .engine import EngineError, LamaEngine, build_engine


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message})


def _decode_base64(value: str) -> bytes:
    if value.startswith("data:"):
        _, _, value = value.partition(",")
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("payload is not valid base64") from exc


def _decode_image(data: bytes, mode: str, label: str) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as exc:
        raise ValueError(f"{label} could not be decoded") from exc
    return image.convert(mode)


def create_app(settings: Settings | None = None, engine: LamaEngine | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = engine or build_engine(settings)
    app = FastAPI(title="taOS image-edit service", version=__version__)
    app.state.settings = settings
    app.state.engine = engine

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
        }

    @app.get("/v1/models")
    def models() -> dict:
        lama = weights_mod.LAMA
        return {
            "models": [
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
        }

    @app.post("/v1/inpaint")
    async def inpaint(request: Request):
        try:
            payload = await request.json()
        except Exception:
            return _error(400, "request body must be a JSON object with 'image' and 'mask'")
        if not isinstance(payload, dict):
            return _error(400, "request body must be a JSON object with 'image' and 'mask'")
        image_value = payload.get("image")
        mask_value = payload.get("mask")
        if not isinstance(image_value, str) or not isinstance(mask_value, str):
            return _error(400, "'image' and 'mask' are required base64 strings")
        try:
            image_bytes = _decode_base64(image_value)
            mask_bytes = _decode_base64(mask_value)
        except ValueError:
            return _error(400, "'image' and 'mask' must be valid base64")
        if len(image_bytes) > settings.max_upload_bytes or len(mask_bytes) > settings.max_upload_bytes:
            return _error(413, f"upload exceeds the {settings.max_upload_bytes} byte limit")
        try:
            image = _decode_image(image_bytes, "RGB", "image")
        except ValueError:
            return _error(400, "image could not be decoded")
        try:
            mask = _decode_image(mask_bytes, "L", "mask")
        except ValueError:
            return _error(400, "mask could not be decoded")
        if mask.size != image.size:
            return _error(
                400,
                f"mask size {mask.size[0]}x{mask.size[1]} does not match "
                f"image size {image.size[0]}x{image.size[1]}",
            )
        if max(image.size) > settings.max_dimension:
            return _error(413, f"image dimensions exceed the {settings.max_dimension} px limit")
        try:
            result = engine.inpaint(np.asarray(image), np.asarray(mask))
        except EngineError as exc:
            return _error(503, str(exc))
        buffer = io.BytesIO()
        Image.fromarray(result).save(buffer, format="PNG")
        return Response(content=buffer.getvalue(), media_type="image/png")

    return app

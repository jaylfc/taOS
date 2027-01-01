# tinyagentos/routes/image_edit_client.py
"""The route's client for the taOS image-edit service (#4491 part 2), and
the small response helpers the route's backend clients share.

Kept out of ``images_edit.py`` so that module stays within its size
baseline; the route re-exports the names it has always carried.
"""
from __future__ import annotations

import asyncio
import base64
import io

import httpx
from fastapi.responses import JSONResponse
from PIL import Image, ImageOps


def _strip_data_uri(b64: str) -> str:
    """Drop a leading ``data:image/...;base64,`` prefix if present."""
    if b64.startswith("data:") and "," in b64:
        return b64.split(",", 1)[1]
    return b64


def _looks_like_image(data: bytes) -> bool:
    """True if *data* starts with a known image magic signature."""
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")  # PNG
        or data.startswith(b"\xff\xd8\xff")  # JPEG
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")  # WEBP
        or data.startswith(b"GIF8")  # GIF
    )


def _require_image(resp: httpx.Response) -> bytes:
    """Return the response body only if it is actually an image.

    IOPaint can answer HTTP 200 with a JSON/text error body (missing plugin,
    bad args, model-load failure). Those bytes would otherwise be saved as a
    ``.png`` and reported as success, handing the user a broken image. Reject
    such a response so it routes into ``_backend_error_response``.

    Some valid backends return image bytes without an ``image/*`` content-type
    (or with ``application/octet-stream``), so accept the body when either the
    content-type is an image or the bytes carry an image magic signature. Only
    raise when it is clearly not an image (e.g. a JSON/text error body).
    """
    content = resp.content
    is_image_type = resp.headers.get("content-type", "").startswith("image/")
    if is_image_type or _looks_like_image(content):
        return content
    raise RuntimeError(f"IOPaint returned non-image response: {resp.text[:300]}")


def _refusal_response(exc: httpx.HTTPStatusError) -> JSONResponse | None:
    """The service's own refusal, when it sent one: a 413 whose JSON body
    carries an ``error`` string (an oversize picture or result, with the
    limit in the text). Surface it unchanged at 413 so the user sees the
    reason; any other status error keeps the route's generic 502."""
    if exc.response.status_code != 413:
        return None
    try:
        body = exc.response.json()
    except ValueError:
        return None
    if isinstance(body, dict) and isinstance(body.get("error"), str) and body["error"]:
        return JSONResponse({"error": body["error"]}, status_code=413)
    return None


# The service's upload limit (services/image-edit MAX_UPLOAD_BYTES, 20 MiB):
# an uprighted picture must stay within what the service accepts.
_SERVICE_UPLOAD_LIMIT = 20 * 1024 * 1024


def _upright_for_edit(image_b64: str, limit: int = _SERVICE_UPLOAD_LIMIT) -> str:
    """Apply the picture's EXIF orientation, if it carries one.

    A phone JPEG's stored pixels are sideways; the browser shows it rotated
    by its EXIF orientation, and the mask is drawn on that rotated view, so
    against the stored pixels the mask has its width and height swapped and
    the service refuses it as the wrong size. Uprighting the picture here
    makes image and mask agree. Pictures without an orientation (and any
    bytes PIL cannot read — the service answers its own clear error for
    those) go through unchanged.

    Two encoding rules keep the uprighted copy sendable: modes PNG cannot
    encode (a CMYK phone JPEG) are converted to RGB first — silently
    keeping the stored pixels would misalign the mask — and an opaque
    picture whose PNG would exceed the service's upload limit is sent as
    JPEG instead, which the service accepts just as well.
    """
    raw = _strip_data_uri(image_b64)
    try:
        img = Image.open(io.BytesIO(base64.b64decode(raw)))
        orientation = img.getexif().get(274) if img.getexif() else None
        if orientation not in (2, 3, 4, 5, 6, 7, 8):
            return raw
        upright = ImageOps.exif_transpose(img)
        if upright.mode == "CMYK":
            upright = upright.convert("RGB")
        buf = io.BytesIO()
        upright.save(buf, format="PNG")
        data = buf.getvalue()
        has_alpha = upright.mode in ("RGBA", "LA", "PA") or "transparency" in upright.info
        if len(data) > limit and not has_alpha:
            # Step the quality down until the upload fits; if even the
            # lowest step is over, the smallest attempt is sent and the
            # service's own limit remains the backstop.
            for quality in (90, 75, 60, 45, 30):
                buf = io.BytesIO()
                upright.convert("RGB").save(buf, format="JPEG", quality=quality)
                data = buf.getvalue()
                if len(data) <= limit:
                    break
        return base64.b64encode(data).decode()
    except Exception:  # noqa: BLE001 — not ours to refuse; the service validates
        return raw


class ImageEditClient:
    """Thin async client for the taOS image-edit service (#4491 part 2).

    Endpoints (services/image-edit):
      POST /v1/inpaint   — JSON {image, mask} base64 in, PNG bytes out.
      POST /v1/remove-bg — JSON {image} base64 in, PNG bytes out (part 3).
      POST /v1/upscale   — JSON {image, scale} base64 in, PNG bytes out (part 3).
    The mirror of :class:`IOPaintClient.inpaint` so ``edit_image`` can call
    either with identical arguments. The service has no outpaint (it
    cannot grow the canvas).
    """

    def __init__(self, base_url: str, *, timeout: float = 300.0):
        self.base = base_url.rstrip("/")
        self.timeout = timeout

    async def inpaint(
        self,
        image_b64: str,
        mask_b64: str,
        *,
        prompt: str = "",
        outpaint: bool = False,
    ) -> bytes:
        if outpaint:
            raise RuntimeError("the image-edit backend does not support outpaint yet")
        # Uprighting decodes and re-encodes the picture; keep that CPU
        # work off the event loop.
        payload = {"image": await asyncio.to_thread(_upright_for_edit, image_b64),
                   "mask": _strip_data_uri(mask_b64)}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(f"{self.base}/v1/inpaint", json=payload)
            resp.raise_for_status()
            return _require_image(resp)

    async def remove_background(self, image_b64: str) -> bytes:
        # A turned phone photo goes through the same EXIF step as
        # erase (in the service the result is the picture as viewed,
        # so it must be uprighted before it is sent, not after).
        # Uprighting decodes and re-encodes; keep it off the event loop.
        payload = {"image": await asyncio.to_thread(_upright_for_edit, image_b64)}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(f"{self.base}/v1/remove-bg", json=payload)
            resp.raise_for_status()
            return _require_image(resp)

    async def upscale(self, image_b64: str, scale: int) -> bytes:
        # Same EXIF step as erase and remove-bg: the service upscales
        # the picture as viewed, so a turned phone photo is uprighted
        # before it is sent. Off the event loop, like the others.
        payload = {
            "image": await asyncio.to_thread(_upright_for_edit, image_b64),
            "scale": scale,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(f"{self.base}/v1/upscale", json=payload)
            resp.raise_for_status()
            return _require_image(resp)


# The no-backend answers the edit routes return, per operation. Kept here
# so images_edit.py stays within its size baseline; the route module
# re-exports them.
_NO_BACKEND = {
    "error": "No image-editing backend installed. Install Image Edit from the Store."
}


# Outpaint needs a backend that can grow the canvas; when only the
# image-edit service is installed it is filtered out of selection, and the
# advice must name a backend that can actually do the operation.
_NO_BACKEND_OUTPAINT = {
    "error": "No outpaint-capable backend installed. Install IOPaint or FLUX Fill from the Store."
}

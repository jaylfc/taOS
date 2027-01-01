"""Part 3 of #4491, second PR: the /api/images/upscale route scenarios.

Through the real route function with the backends' HTTP stubbed: a new
image-edit service that has the capability, an older one without it,
IOPaint only, neither, a refused size, a turned photo and a transparent
picture. The service-side tests live in
tests/test_image_edit_part3_upscale.py.
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import respx
from PIL import Image


def _png_b64(width=8, height=8, color=(20, 120, 200)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _jpeg_with_exif(width: int, height: int, orientation: int) -> str:
    img = Image.new("RGB", (width, height), (200, 30, 30))
    exif = Image.Exif()
    exif[274] = orientation
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return base64.b64encode(buf.getvalue()).decode()


def _backend(name, btype, priority=10):
    return SimpleNamespace(name=name, type=btype, priority=priority, url=f"http://{name}")


class _FakeCatalog:
    def __init__(self, by_cap):
        self._by_cap = by_cap

    def backends_with_capability(self, capability):
        return list(self._by_cap.get(capability, []))


def _route_request(tmp_path, catalog):
    app_state = SimpleNamespace(backend_catalog=catalog, config_path=str(tmp_path / "config.json"))
    return SimpleNamespace(app=SimpleNamespace(state=app_state), state=SimpleNamespace(user_id="u1"))


def _seed_source(tmp_path, data: bytes, name="src.png") -> Path:
    user_images_dir = tmp_path / "workspace" / "users" / "u1" / "images" / "generated"
    user_images_dir.mkdir(parents=True, exist_ok=True)
    (user_images_dir / name).write_bytes(data)
    return user_images_dir


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_prefers_the_new_service(tmp_path):
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    user_images_dir = _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(32, 32, color=(9, 9, 9)))
    route = respx.post("http://ie/v1/upscale").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({
        "upscale": [_backend("io", "iopaint"), _backend("ie", "image-edit")],
    })
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.png", scale=4))
    assert route.called
    payload = json.loads(route.calls.last.request.content)
    assert payload["scale"] == 4
    assert result["status"] == "edited" and result["backend"] == "image-edit"
    assert (user_images_dir / result["filename"]).read_bytes() == result_png


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_falls_back_to_iopaint_for_an_older_service(tmp_path):
    """An image-edit install without the endpoint does not have the
    capability in the catalog, so the route keeps using IOPaint."""
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(16, 16, color=(9, 9, 9)))
    plugin = respx.post("http://io/api/v1/run_plugin_gen_image").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({
        "image-editing": [_backend("ie", "image-edit")],
        "upscale": [_backend("io", "iopaint")],
    })
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.png", scale=2))
    assert plugin.called
    assert json.loads(plugin.calls.last.request.content)["name"] == "RealESRGAN"
    assert result["backend"] == "iopaint"


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_with_only_iopaint_is_unchanged(tmp_path):
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(16, 16, color=(9, 9, 9)))
    plugin = respx.post("http://io/api/v1/run_plugin_gen_image").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"upscale": [_backend("io", "iopaint")]})
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.png"))
    assert plugin.called
    assert result["backend"] == "iopaint"


@pytest.mark.asyncio
async def test_upscale_route_without_a_backend_names_image_edit(tmp_path):
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result = await upscale_image(
        _route_request(tmp_path, _FakeCatalog({})), UpscaleRequest(image_ref="src.png"))
    assert result.status_code == 503
    error = json.loads(result.body)["error"]
    assert "Image Edit" in error


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_surfaces_a_refused_size(tmp_path):
    """The service refuses a result over its limit before decoding
    (413); the route must surface that as an error, never save."""
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    user_images_dir = _seed_source(tmp_path, base64.b64decode(_png_b64()))
    respx.post("http://ie/v1/upscale").mock(
        return_value=httpx.Response(413, json={"error": "this picture is too large to upscale on this machine: over the tile limit"}))
    catalog = _FakeCatalog({"upscale": [_backend("ie", "image-edit")]})
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.png", scale=4))
    assert result.status_code == 413
    assert json.loads(result.body)["error"] == (
        "this picture is too large to upscale on this machine: over the tile limit")
    assert sorted(p.name for p in user_images_dir.iterdir()) == ["src.png"]


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_keeps_generic_502_for_a_non_413_backend_error(tmp_path):
    """A non-413 backend error keeps the existing generic 502: the
    service's own error text is only surfaced for a 413 refusal."""
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    respx.post("http://ie/v1/upscale").mock(
        return_value=httpx.Response(500, json={"error": "backend exploded"}))
    catalog = _FakeCatalog({"upscale": [_backend("ie", "image-edit")]})
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.png", scale=4))
    assert result.status_code == 502
    assert json.loads(result.body)["error"] == "Editing backend returned error: 500"


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_uprights_a_turned_photo(tmp_path):
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    _seed_source(tmp_path, base64.b64decode(_jpeg_with_exif(8, 16, 6)), name="src.jpg")
    route = respx.post("http://ie/v1/upscale").mock(
        return_value=httpx.Response(200, content=base64.b64decode(_png_b64()),
                                    headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"upscale": [_backend("ie", "image-edit")]})
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.jpg", scale=4))
    assert route.called
    payload = json.loads(route.calls.last.request.content)
    sent = Image.open(io.BytesIO(base64.b64decode(payload["image"])))
    assert sent.size == (16, 8)
    assert result["backend"] == "image-edit"


@pytest.mark.asyncio
@respx.mock
async def test_upscale_route_keeps_a_transparent_picture_transparent(tmp_path):
    from tinyagentos.routes.images_edit import UpscaleRequest, upscale_image

    rgba = Image.new("RGBA", (16, 16), (200, 40, 40, 255))
    rgba.putpixel((0, 0), (200, 40, 40, 0))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    user_images_dir = _seed_source(tmp_path, buf.getvalue())
    bigger = Image.new("RGBA", (64, 64), (200, 40, 40, 255))
    bigger.putpixel((63, 63), (200, 40, 40, 0))
    out_buf = io.BytesIO()
    bigger.save(out_buf, format="PNG")
    respx.post("http://ie/v1/upscale").mock(
        return_value=httpx.Response(200, content=out_buf.getvalue(),
                                    headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"upscale": [_backend("ie", "image-edit")]})
    result = await upscale_image(
        _route_request(tmp_path, catalog), UpscaleRequest(image_ref="src.png", scale=4))
    saved = Image.open(user_images_dir / result["filename"])
    assert saved.mode == "RGBA"
    assert saved.getpixel((63, 63))[3] == 0

"""Part 3 of #4491, first PR: the /api/images/remove-bg route scenarios.

Through the real route function with the backends' HTTP stubbed: a new
image-edit service that has the capability, an older one without it,
IOPaint only, neither, a refused size, a turned photo and a transparent
picture. The service-side and catalog tests live in
tests/test_image_edit_part3.py.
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


# ------------------------------------------------------------------ the routes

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
async def test_remove_bg_route_prefers_the_new_service(tmp_path):
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    user_images_dir = _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(color=(9, 9, 9)))
    route = respx.post("http://ie/v1/remove-bg").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({
        "background-removal": [_backend("io", "iopaint"), _backend("ie", "image-edit")],
    })
    result = await remove_background(_route_request(tmp_path, catalog), RemoveBgRequest(image_ref="src.png"))
    assert route.called
    assert result["status"] == "edited" and result["backend"] == "image-edit"
    assert (user_images_dir / result["filename"]).read_bytes() == result_png


@pytest.mark.asyncio
@respx.mock
async def test_remove_bg_route_falls_back_to_iopaint_for_an_older_service(tmp_path):
    """An image-edit install without the endpoint does not have the
    capability in the catalog, so the route keeps using IOPaint."""
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(color=(9, 9, 9)))
    plugin = respx.post("http://io/api/v1/run_plugin_gen_image").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({
        "image-editing": [_backend("ie", "image-edit")],
        "background-removal": [_backend("io", "iopaint")],
    })
    result = await remove_background(_route_request(tmp_path, catalog), RemoveBgRequest(image_ref="src.png"))
    assert plugin.called
    assert json.loads(plugin.calls.last.request.content)["name"] == "RemoveBG"
    assert result["backend"] == "iopaint"


@pytest.mark.asyncio
@respx.mock
async def test_remove_bg_route_with_only_iopaint_is_unchanged(tmp_path):
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(color=(9, 9, 9)))
    plugin = respx.post("http://io/api/v1/run_plugin_gen_image").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"background-removal": [_backend("io", "iopaint")]})
    result = await remove_background(_route_request(tmp_path, catalog), RemoveBgRequest(image_ref="src.png"))
    assert plugin.called
    assert result["backend"] == "iopaint"


@pytest.mark.asyncio
async def test_remove_bg_route_without_a_backend_names_image_edit(tmp_path):
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    _seed_source(tmp_path, base64.b64decode(_png_b64()))
    result = await remove_background(
        _route_request(tmp_path, _FakeCatalog({})), RemoveBgRequest(image_ref="src.png"))
    assert result.status_code == 503
    error = json.loads(result.body)["error"]
    assert "Image Edit" in error


@pytest.mark.asyncio
@respx.mock
async def test_remove_bg_route_surfaces_a_refused_size(tmp_path):
    """The service refuses an oversize picture before decoding (413);
    the route must surface that as an error, never save a result."""
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    user_images_dir = _seed_source(tmp_path, base64.b64decode(_png_b64()))
    respx.post("http://ie/v1/remove-bg").mock(
        return_value=httpx.Response(413, json={"error": "image dimensions exceed the 8192 px limit"}))
    catalog = _FakeCatalog({"background-removal": [_backend("ie", "image-edit")]})
    result = await remove_background(_route_request(tmp_path, catalog), RemoveBgRequest(image_ref="src.png"))
    assert result.status_code == 413
    assert json.loads(result.body)["error"] == "image dimensions exceed the 8192 px limit"
    assert sorted(p.name for p in user_images_dir.iterdir()) == ["src.png"]


@pytest.mark.asyncio
@respx.mock
async def test_remove_bg_route_uprights_a_turned_photo(tmp_path):
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    _seed_source(tmp_path, base64.b64decode(_jpeg_with_exif(8, 16, 6)), name="src.jpg")
    route = respx.post("http://ie/v1/remove-bg").mock(
        return_value=httpx.Response(200, content=base64.b64decode(_png_b64()),
                                    headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"background-removal": [_backend("ie", "image-edit")]})
    result = await remove_background(_route_request(tmp_path, catalog), RemoveBgRequest(image_ref="src.jpg"))
    assert route.called
    payload = json.loads(route.calls.last.request.content)
    sent = Image.open(io.BytesIO(base64.b64decode(payload["image"])))
    assert sent.size == (16, 8)
    assert result["backend"] == "image-edit"


@pytest.mark.asyncio
@respx.mock
async def test_remove_bg_route_keeps_a_transparent_picture_transparent(tmp_path):
    from tinyagentos.routes.images_edit import RemoveBgRequest, remove_background

    rgba = Image.new("RGBA", (16, 16), (200, 40, 40, 255))
    rgba.putpixel((0, 0), (200, 40, 40, 0))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    user_images_dir = _seed_source(tmp_path, buf.getvalue())
    cutout = Image.new("RGBA", (16, 16), (200, 40, 40, 255))
    cutout.putpixel((15, 15), (200, 40, 40, 0))
    out_buf = io.BytesIO()
    cutout.save(out_buf, format="PNG")
    respx.post("http://ie/v1/remove-bg").mock(
        return_value=httpx.Response(200, content=out_buf.getvalue(),
                                    headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"background-removal": [_backend("ie", "image-edit")]})
    result = await remove_background(_route_request(tmp_path, catalog), RemoveBgRequest(image_ref="src.png"))
    saved = Image.open(user_images_dir / result["filename"])
    assert saved.mode == "RGBA"
    assert saved.getpixel((15, 15))[3] == 0



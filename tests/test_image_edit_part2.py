"""Part 2 of #4491: the image-edit service wired into taOS.

Adapter, catalog entry, manifest, and route dispatch for the ``image-edit``
backend type. Existing IOPaint installs keep working exactly as today: the
tier preference only changes when an image-edit backend is actually present.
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

from tinyagentos.routes.images_edit import (
    _NO_BACKEND,
    EditRequest,
    ImageEditClient,
    _get_edit_backend,
    edit_image,
)

ROOT = Path(__file__).resolve().parent.parent


def _png_b64(width=8, height=8, color=(20, 120, 200)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _jpeg_with_exif(width: int, height: int, orientation: int) -> str:
    """A JPEG whose stored pixels are width x height but whose EXIF
    orientation says the picture is meant to be viewed rotated."""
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


def _request_with_catalog(catalog):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(backend_catalog=catalog)),
        state=SimpleNamespace(user_id="u1"),
    )


# ------------------------------------------------------------- tier preference

def test_fast_tier_prefers_image_edit_over_iopaint():
    catalog = _FakeCatalog({"image-editing": [
        _backend("io", "iopaint"), _backend("ie", "image-edit"), _backend("flux", "flux-fill")]})
    _url, btype, name = _get_edit_backend(_request_with_catalog(catalog), "image-editing", "fast")
    assert (btype, name) == ("image-edit", "ie")


def test_iopaint_only_install_resolves_exactly_as_before():
    catalog = _FakeCatalog({"image-editing": [_backend("io", "iopaint")]})
    req = _request_with_catalog(catalog)
    assert _get_edit_backend(req, "image-editing", "fast")[1] == "iopaint"
    assert _get_edit_backend(req, "image-editing", "quality")[1] == "iopaint"


def test_quality_tier_still_prefers_flux_fill_then_image_edit():
    catalog = _FakeCatalog({"image-editing": [
        _backend("io", "iopaint"), _backend("ie", "image-edit"), _backend("flux", "flux-fill")]})
    req = _request_with_catalog(catalog)
    assert _get_edit_backend(req, "image-editing", "quality")[1] == "flux-fill"
    catalog2 = _FakeCatalog({"image-editing": [_backend("io", "iopaint"), _backend("ie", "image-edit")]})
    assert _get_edit_backend(_request_with_catalog(catalog2), "image-editing", "quality")[1] == "image-edit"


def test_no_backend_message_names_the_new_service():
    assert "Image Edit" in _NO_BACKEND["error"]
    assert "IOPaint" not in _NO_BACKEND["error"]


# ------------------------------------------------------------------ the client

@pytest.mark.asyncio
@respx.mock
async def test_client_posts_to_v1_inpaint_and_returns_png():
    result_png = base64.b64decode(_png_b64(color=(1, 2, 3)))
    route = respx.post("http://ie:30910/v1/inpaint").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    client = ImageEditClient("http://ie:30910")
    out = await client.inpaint(_png_b64(), _png_b64(color=(255, 255, 255)))
    assert route.called
    payload = json.loads(route.calls.last.request.content)
    assert set(payload) == {"image", "mask"}
    assert out == result_png


@pytest.mark.asyncio
@respx.mock
async def test_client_uprights_an_exif_rotated_photo_before_sending():
    """A phone JPEG stored 8x16 with orientation 6 is viewed 16x8; the mask is
    drawn on that view. The adapter sends the picture upright, so the two
    agree in size and the service does not refuse with a wrong-size 400."""
    route = respx.post("http://ie:30910/v1/inpaint").mock(
        return_value=httpx.Response(200, content=base64.b64decode(_png_b64()),
                                    headers={"content-type": "image/png"}))
    client = ImageEditClient("http://ie:30910")
    stored = _jpeg_with_exif(8, 16, 6)
    await client.inpaint(stored, _png_b64(width=16, height=8, color=(255, 255, 255)))
    payload = json.loads(route.calls.last.request.content)
    sent = Image.open(io.BytesIO(base64.b64decode(payload["image"])))
    mask = Image.open(io.BytesIO(base64.b64decode(payload["mask"])))
    assert sent.size == mask.size == (16, 8)


@pytest.mark.asyncio
@respx.mock
async def test_client_passes_an_unrotated_image_through_unchanged():
    route = respx.post("http://ie:30910/v1/inpaint").mock(
        return_value=httpx.Response(200, content=base64.b64decode(_png_b64()),
                                    headers={"content-type": "image/png"}))
    client = ImageEditClient("http://ie:30910")
    original = _png_b64()
    await client.inpaint(original, _png_b64(color=(255, 255, 255)))
    payload = json.loads(route.calls.last.request.content)
    assert payload["image"] == original


@pytest.mark.asyncio
@respx.mock
async def test_client_rejects_a_non_image_200():
    respx.post("http://ie:30910/v1/inpaint").mock(
        return_value=httpx.Response(200, json={"error": "model missing"}))
    client = ImageEditClient("http://ie:30910")
    with pytest.raises(Exception):
        await client.inpaint(_png_b64(), _png_b64())


# ------------------------------------------------------------- route dispatch

@pytest.mark.asyncio
@respx.mock
async def test_edit_image_fast_routes_to_image_edit(tmp_path):
    user_images_dir = tmp_path / "workspace" / "users" / "u1" / "images" / "generated"
    user_images_dir.mkdir(parents=True)
    (user_images_dir / "src.png").write_bytes(base64.b64decode(_png_b64()))
    result_png = base64.b64decode(_png_b64(color=(9, 9, 9)))
    route = respx.post("http://ie/v1/inpaint").mock(
        return_value=httpx.Response(200, content=result_png, headers={"content-type": "image/png"}))
    catalog = _FakeCatalog({"image-editing": [_backend("io", "iopaint"), _backend("ie", "image-edit")]})
    app_state = SimpleNamespace(backend_catalog=catalog, config_path=str(tmp_path / "config.json"))
    request = SimpleNamespace(app=SimpleNamespace(state=app_state), state=SimpleNamespace(user_id="u1"))
    body = EditRequest(image_ref="src.png", op="erase", mask=_png_b64(), tier="fast")
    result = await edit_image(request, body)
    assert route.called
    assert result["status"] == "edited" and result["backend"] == "image-edit"
    assert (user_images_dir / result["filename"]).read_bytes() == result_png


# ------------------------------------------------------- catalog and providers

def test_catalog_capabilities_for_image_edit():
    from tinyagentos.scheduler.backend_catalog import BACKEND_CAPABILITIES

    # Erase only in part 2: remove-bg and upscale arrive with the endpoints
    # in part 3, and are not advertised before the service can serve them.
    assert BACKEND_CAPABILITIES["image-edit"] == {"image-editing"}


def test_image_edit_is_a_known_backend_type():
    from tinyagentos.providers import ALL_TYPES, IMAGE_GEN_TYPES

    assert "image-edit" in ALL_TYPES
    assert "image-edit" in IMAGE_GEN_TYPES


# ------------------------------------------------------------------ the adapter

@pytest.mark.asyncio
async def test_adapter_health_reads_health_and_models():
    from tinyagentos.backend_adapters import ImageEditAdapter, get_adapter

    assert isinstance(get_adapter("image-edit"), ImageEditAdapter)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "service": "image-edit",
                                             "model_loaded": True})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"models": [
                {"id": "lama", "name": "LaMa (big-lama)", "op": "inpaint",
                 "license": "Apache-2.0", "license_class": "permissive",
                 "device": "cpu", "loaded": True, "weights": "present"}]})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        result = await ImageEditAdapter().health(client, "http://ie:30910")
    assert result["status"] == "ok"
    assert result["models"] == [{"name": "lama", "size_mb": 0}]


@pytest.mark.asyncio
async def test_adapter_health_reports_error_when_down():
    from tinyagentos.backend_adapters import ImageEditAdapter

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "no"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        result = await ImageEditAdapter().health(client, "http://ie:30910")
    assert result["status"] == "error" and result["models"] == []


# ------------------------------------------------------------------ the manifest

def test_manifest_registers_an_image_edit_backend(tmp_path):
    import yaml

    from tinyagentos.config import AppConfig, auto_register_from_manifest

    manifest = ROOT / "app-catalog" / "services" / "image-edit" / "manifest.yaml"
    data = yaml.safe_load(manifest.read_text())
    assert data["id"] == "image-edit"
    assert data["lifecycle"]["backend_type"] == "image-edit"
    assert data["lifecycle"]["default_url"] == "http://127.0.0.1:30910"
    assert data["install"]["script"] == "scripts/install-image-edit.sh"
    assert (ROOT / data["install"]["script"]).exists()
    assert data["license_class"] == "permissive"

    config = AppConfig()
    assert auto_register_from_manifest(manifest, config) is True
    entry = config.backends[-1]
    assert entry["type"] == "image-edit" and entry["url"] == "http://127.0.0.1:30910"


# ------------------------------------------------------- the service's own bind

def _service_config():
    """The service's config module, loaded from its file: the service is a
    standalone package, not part of tinyagentos."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "ie_config", ROOT / "services" / "image-edit" / "image_edit" / "config.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look the module up by name
    spec.loader.exec_module(mod)
    return mod


def test_service_refuses_a_network_bind_by_default():
    mod = _service_config()
    with pytest.raises(ValueError, match="loopback"):
        mod.Settings(host="0.0.0.0")


def test_service_allows_a_network_bind_only_with_the_explicit_flag():
    mod = _service_config()
    settings = mod.Settings.from_env({"TAOS_IMAGE_EDIT_HOST": "0.0.0.0",
                                      "TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK": "1"})
    assert settings.host == "0.0.0.0"
    with pytest.raises(ValueError, match="loopback"):
        mod.Settings.from_env({"TAOS_IMAGE_EDIT_HOST": "0.0.0.0"})

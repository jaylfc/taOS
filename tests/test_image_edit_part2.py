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


# ---------------------------------------------------------------------------
# CodeRabbit round on PR #5113: seven findings, six change the code (the
# seventh — Store installs registering only at restart — is pre-existing
# platform behaviour shared with IOPaint and is answered on the PR).
# ---------------------------------------------------------------------------

import os
import threading

from tinyagentos.routes import image_edit_client


def test_outpaint_never_selects_image_edit():
    """Extend grows the canvas; the image-edit service cannot, so selection
    must not pick it for outpaint even when it wins the tier preference."""
    catalog = _FakeCatalog({"image-editing": [
        _backend("io", "iopaint"), _backend("ie", "image-edit"), _backend("flux", "flux-fill")]})
    req = _request_with_catalog(catalog)
    assert _get_edit_backend(req, "image-editing", "fast", operation="outpaint")[1] == "iopaint"
    catalog2 = _FakeCatalog({"image-editing": [
        _backend("io", "iopaint"), _backend("ie", "image-edit")]})
    req2 = _request_with_catalog(catalog2)
    assert _get_edit_backend(req2, "image-editing", "quality", operation="outpaint")[1] == "iopaint"
    # erase keeps the part-2 preference
    assert _get_edit_backend(req2, "image-editing", "fast", operation="erase")[1] == "image-edit"
    assert _get_edit_backend(req2, "image-editing", "fast")[1] == "image-edit"


def test_no_backend_message_for_iopaint_only_operations():
    """Part 2 left remove-bg and upscale on IOPaint, with a message to
    match; part 3 of #4491 moved both to image-edit, so the shared
    message naming Image Edit now covers every operation and the
    IOPaint-only message is gone (the part-3 route tests pin the new
    503 answers)."""
    import tinyagentos.routes.images_edit as route

    assert not hasattr(route, "_NO_BACKEND_IOPAINT")
    assert "Image Edit" in _NO_BACKEND["error"]


def test_uprighting_a_cmyk_jpeg_does_not_silently_keep_the_stored_pixels():
    """PNG cannot encode CMYK: the uprighted copy must be converted, not
    dropped back to the un-rotated original (which would misalign the mask)."""
    img = Image.new("CMYK", (8, 4))
    px = img.load()
    for x in range(8):
        for y in range(4):
            px[x, y] = (0, 0, 0, 0) if x < 4 else (255, 0, 0, 0)
    exif = Image.Exif()
    exif[274] = 2  # mirror horizontal: dimensions stay, pixels flip
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    out = image_edit_client._upright_for_edit(base64.b64encode(buf.getvalue()).decode())
    sent = Image.open(io.BytesIO(base64.b64decode(out)))
    assert sent.format == "PNG" and sent.mode == "RGB"
    # mirrored: the left edge now carries the cyan half (R near 0 in RGB),
    # the right edge the white half (R near 255) — JPEG noise aside
    assert sent.getpixel((0, 1))[0] < 10
    assert sent.getpixel((7, 1))[0] > 245


def test_uprighted_photo_stays_within_the_service_upload_limit():
    """A big phone photo uprighted to PNG can pass the service's 20 MiB
    upload limit and come back as a 502; an opaque picture is re-encoded
    as JPEG instead, which the service accepts."""
    img = Image.frombytes("RGB", (1200, 1600), os.urandom(1200 * 1600 * 3))
    exif = Image.Exif()
    exif[274] = 6
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, exif=exif)
    # shrink the limit for the test instead of building a 26 MB picture:
    # the noise PNG is ~5.7 MB, its JPEG ~2.9 MB, so a 4 MB limit separates them
    out = image_edit_client._upright_for_edit(
        base64.b64encode(buf.getvalue()).decode(), limit=4 * 1024 * 1024)
    sent_bytes = base64.b64decode(out)
    sent = Image.open(io.BytesIO(sent_bytes))
    assert sent.format == "JPEG"
    assert len(sent_bytes) <= 4 * 1024 * 1024
    assert sent.size == (1600, 1200)  # still uprighted


@pytest.mark.asyncio
@respx.mock
async def test_uprighting_runs_off_the_event_loop(monkeypatch):
    seen = {}

    def slow_upright(b64, limit=None):
        seen["thread"] = threading.get_ident()
        return b64

    monkeypatch.setattr(image_edit_client, "_upright_for_edit", slow_upright)
    respx.post("http://ie:30910/v1/inpaint").mock(
        return_value=httpx.Response(200, content=base64.b64decode(_png_b64()),
                                    headers={"content-type": "image/png"}))
    client = ImageEditClient("http://ie:30910")
    await client.inpaint(_png_b64(), _png_b64(color=(255, 255, 255)))
    assert seen["thread"] != threading.get_ident()


# ---------------------------------------------------------------------------
# CodeRabbit round 2 on PR #5113 (head 4a63e72).
# ---------------------------------------------------------------------------

from tinyagentos.routes.images_edit import edit_capabilities


@pytest.mark.asyncio
async def test_capabilities_report_outpaint_separately():
    """Extend must not be enabled by erase's availability: with only the
    image-edit service healthy, image_editing is true but outpaint is not."""
    only_ie = _FakeCatalog({"image-editing": [_backend("ie", "image-edit")]})
    caps = await edit_capabilities(_request_with_catalog(only_ie))
    assert caps["image_editing"] is True
    assert caps["outpaint"] is False
    with_io = _FakeCatalog({"image-editing": [
        _backend("ie", "image-edit"), _backend("io", "iopaint")]})
    caps = await edit_capabilities(_request_with_catalog(with_io))
    assert caps["outpaint"] is True


@pytest.mark.asyncio
@respx.mock
async def test_outpaint_with_only_image_edit_advises_a_capable_backend(tmp_path):
    """The 503 for an outpaint no installed backend can do must not advise
    installing the very service that is installed and cannot do it."""
    user_images_dir = tmp_path / "workspace" / "users" / "u1" / "images" / "generated"
    user_images_dir.mkdir(parents=True)
    (user_images_dir / "src.png").write_bytes(base64.b64decode(_png_b64()))
    catalog = _FakeCatalog({"image-editing": [_backend("ie", "image-edit")]})
    app_state = SimpleNamespace(backend_catalog=catalog, config_path=str(tmp_path / "config.json"))
    request = SimpleNamespace(app=SimpleNamespace(state=app_state), state=SimpleNamespace(user_id="u1"))
    body = EditRequest(image_ref="src.png", op="outpaint", mask=_png_b64(), tier="fast")
    result = await edit_image(request, body)
    assert result.status_code == 503
    error = json.loads(result.body)["error"]
    assert "IOPaint" in error and "FLUX" in error
    assert "Install Image Edit" not in error


def test_uprighting_steps_quality_down_until_within_the_limit():
    """If the quality-90 JPEG still exceeds the service limit, the client
    steps the quality down instead of sending an upload the service 413s."""
    img = Image.frombytes("RGB", (800, 1000), os.urandom(800 * 1000 * 3))
    exif = Image.Exif()
    exif[274] = 6
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, exif=exif)
    # PNG of this noise is ~2.4 MB; JPEG q90 ~719 KB, q60 ~379 KB
    out = image_edit_client._upright_for_edit(
        base64.b64encode(buf.getvalue()).decode(), limit=400_000)
    sent_bytes = base64.b64decode(out)
    sent = Image.open(io.BytesIO(sent_bytes))
    assert sent.format == "JPEG"
    assert len(sent_bytes) <= 400_000
    assert sent.size == (1000, 800)



# ---------------------------------------------------------------------------
# jaylfc review round on PR #5113 (review 6519831081): the no-backend
# messages must live only in the client module, not be duplicated in the
# route. (The installer health-wait tests from the same review live in
# tests/test_image_edit_installers.py, with the other installer tests.)
# ---------------------------------------------------------------------------

def test_route_no_backend_messages_are_the_client_objects():
    """The route must import the no-backend messages from the client
    module, not keep equal-but-separate local copies."""
    from tinyagentos.routes import image_edit_client as client
    from tinyagentos.routes import images_edit as route

    assert route._NO_BACKEND is client._NO_BACKEND
    assert route._NO_BACKEND_OUTPAINT is client._NO_BACKEND_OUTPAINT

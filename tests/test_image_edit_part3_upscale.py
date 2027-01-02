"""#4491 part 3 (PR-B): the image-edit service's upscale endpoint.

The service side of upscale: /v1/upscale on the bundled Real-ESRGAN
export, the /v1/models listing rule for bundled weights, result-size
refusal before decoding, tiling, alpha handling, idle unload, and the
controller client that calls it.
"""

import base64
import io
import json
import os

import httpx
import numpy as np
import pytest
import respx
from PIL import Image

from tests.image_edit_helper import (
    FakeUpscaleSession,
    b64,
    make_settings,
    make_upscale_client,
    png_bytes,
)


def png_b64(image: Image.Image) -> str:
    return b64(png_bytes(image))

from image_edit import weights as weights_mod
from image_edit.config import Settings
from image_edit.upscale import UpscaleEngine, build_upscale_engine
from image_edit.weights import REALESR


# ---- the listing rule for bundled weights -----------------------------


def test_models_omits_realesr_when_weights_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(weights_mod, "_BUNDLED_DIR", tmp_path / "no-bundle")
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    ids = {entry["id"] for entry in client.get("/v1/models").json()["models"]}
    assert "realesr" not in ids


def test_models_lists_realesr_when_weights_present(tmp_path, monkeypatch):
    monkeypatch.setattr(weights_mod, "_BUNDLED_DIR", tmp_path / "no-bundle")
    settings = make_settings(tmp_path)
    settings.model_dir.mkdir(parents=True, exist_ok=True)
    target = settings.model_dir / REALESR.filename
    with target.open("wb") as fh:
        fh.truncate(REALESR.size)
    client, _session = make_upscale_client(settings)
    entries = {e["id"]: e for e in client.get("/v1/models").json()["models"]}
    assert entries["realesr"]["op"] == "upscale"
    assert entries["realesr"]["license_class"] == "permissive"
    health = client.get("/health").json()
    assert health["models"]["realesr"]["weights_present"] is True


def test_bundled_weights_materialise_with_hash_check(tmp_path, monkeypatch):
    # The committed bundle is the verified export: ensure_weights
    # copies it into the model dir without any network access.
    settings = make_settings(tmp_path)
    target = weights_mod.ensure_weights(settings, REALESR)
    assert target.read_bytes() == weights_mod.bundled_weights_path(REALESR).read_bytes()


# ---- /v1/upscale -------------------------------------------------------


def test_upscale_4x_dimensions_and_pixels(tmp_path):
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    source = png_b64(Image.new("RGB", (16, 12), (200, 30, 30)))
    resp = client.post("/v1/upscale", json={"image": source, "scale": 4})
    assert resp.status_code == 200, resp.text
    out = Image.open(io.BytesIO(resp.content))
    assert out.size == (64, 48)
    assert out.convert("RGB").getpixel((40, 20)) == (200, 30, 30)


def test_upscale_2x_dimensions(tmp_path):
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    source = png_b64(Image.new("RGB", (16, 12), (10, 200, 30)))
    resp = client.post("/v1/upscale", json={"image": source, "scale": 2})
    assert resp.status_code == 200, resp.text
    out = Image.open(io.BytesIO(resp.content))
    assert out.size == (32, 24)


def test_upscale_rejects_unknown_scale(tmp_path):
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    source = png_b64(Image.new("RGB", (8, 8)))
    resp = client.post("/v1/upscale", json={"image": source, "scale": 3})
    assert resp.status_code == 400


def test_upscale_result_size_refused_before_decoding(tmp_path):
    # 32x32 at 4x is 128px, over the 64px result limit: refused from
    # the header alone — a body whose pixel data is garbage still gets
    # the 413, proving nothing tried to decode it first.
    settings = make_settings(tmp_path, max_result_dimension=64)
    client, _session = make_upscale_client(settings)
    good = png_b64(Image.new("RGB", (32, 32)))
    resp = client.post("/v1/upscale", json={"image": good, "scale": 4})
    assert resp.status_code == 413
    raw = bytearray(base64.b64decode(good))
    idat = raw.index(b"IDAT")
    raw[idat + 6 : idat + 22] = b"\xff" * 16  # pixel data ruined; header intact
    corrupted = base64.b64encode(bytes(raw)).decode()
    resp = client.post("/v1/upscale", json={"image": corrupted, "scale": 4})
    assert resp.status_code == 413, resp.text


def test_upscale_preserves_alpha(tmp_path):
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    source = png_b64(Image.new("RGBA", (8, 8), (10, 20, 30, 128)))
    resp = client.post("/v1/upscale", json={"image": source, "scale": 4})
    assert resp.status_code == 200, resp.text
    out = Image.open(io.BytesIO(resp.content))
    assert out.size == (32, 32)
    assert out.getpixel((16, 16))[3] == 128


def test_upscale_tiling_seam_lands_on_the_boundary(tmp_path):
    # 512 wide crosses the engine's 384px tiling threshold; the
    # red/black boundary sits exactly on the 256px tile seam.
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    img = Image.new("RGB", (512, 16), (0, 0, 0))
    img.paste(Image.new("RGB", (256, 16), (255, 0, 0)), (0, 0))
    resp = client.post("/v1/upscale", json={"image": png_b64(img), "scale": 4})
    assert resp.status_code == 200, resp.text
    out = Image.open(io.BytesIO(resp.content)).convert("RGB")
    assert out.size == (2048, 64)
    assert out.getpixel((1023, 8)) == (255, 0, 0)
    assert out.getpixel((1024, 8)) == (0, 0, 0)


def test_upscale_engine_unloads_after_idle(tmp_path):
    clock = {"now": 1000.0}
    session = FakeUpscaleSession()
    engine = UpscaleEngine(
        session_factory=lambda: session,
        unload_after_seconds=60,
        clock=lambda: clock["now"],
    )
    engine.upscale(np.zeros((4, 4, 3), dtype=np.uint8), 4)
    assert engine.loaded
    clock["now"] += 61
    engine.unload_if_idle()
    assert not engine.loaded


def test_max_result_dimension_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION", "4096")
    settings = Settings.from_env()
    assert settings.max_result_dimension == 4096
    monkeypatch.setenv("TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION", "0")
    with pytest.raises(ValueError):
        Settings.from_env()


# ---- the controller client ---------------------------------------------


@pytest.mark.asyncio
@respx.mock
async def test_client_upscale_posts_image_and_scale():
    from tinyagentos.routes.images_edit import ImageEditClient

    result_png = base64.b64decode(png_b64(Image.new("RGB", (8, 8))))
    route = respx.post("http://ie:30910/v1/upscale").mock(
        return_value=httpx.Response(
            200, content=result_png, headers={"content-type": "image/png"}
        )
    )
    out = await ImageEditClient("http://ie:30910").upscale(
        png_b64(Image.new("RGB", (4, 4))), 2
    )
    assert route.called
    payload = json.loads(route.calls.last.request.content)
    assert payload["scale"] == 2
    assert out == result_png


@pytest.mark.asyncio
@respx.mock
async def test_client_upscale_uprights_a_turned_photo():
    from tinyagentos.routes.images_edit import ImageEditClient

    route = respx.post("http://ie:30910/v1/upscale").mock(
        return_value=httpx.Response(
            200,
            content=base64.b64decode(png_b64(Image.new("RGB", (8, 8)))),
            headers={"content-type": "image/png"},
        )
    )
    img = Image.new("RGB", (40, 20), (90, 90, 90))
    exif = Image.Exif()
    exif[274] = 6
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    turned = base64.b64encode(buf.getvalue()).decode()
    await ImageEditClient("http://ie:30910").upscale(turned, 4)
    payload = json.loads(route.calls.last.request.content)
    sent = Image.open(io.BytesIO(base64.b64decode(payload["image"])))
    assert sent.size == (20, 40)


# ---- the real model, opt-in --------------------------------------------


@pytest.mark.skipif(
    os.environ.get("TAOS_IMAGE_EDIT_REAL_MODEL") != "1",
    reason="opt-in real-model smoke test (TAOS_IMAGE_EDIT_REAL_MODEL=1)",
)
def test_real_realesr_upscale(tmp_path):
    from image_edit.weights import ensure_weights

    settings = make_settings(tmp_path)
    ensure_weights(settings, REALESR)
    engine = build_upscale_engine(settings)
    rng = np.random.default_rng(7)
    image = (rng.random((96, 128, 3)) * 255).astype(np.uint8)
    out4 = engine.upscale(image, 4)
    assert out4.shape == (384, 512, 3)
    assert float(out4.std()) > 1.0
    out2 = engine.upscale(image, 2)
    assert out2.shape == (192, 256, 3)


def test_upscale_tiling_seam_at_2x(tmp_path):
    # The 2x path assembles its result tile by tile at 2x size (never
    # a whole 4x intermediate); the seam must still land exactly on
    # the boundary. Assertions sit 32 output px from the seam, clear
    # of the Lanczos ringing a step edge produces.
    settings = make_settings(tmp_path)
    client, _session = make_upscale_client(settings)
    img = Image.new("RGB", (512, 16), (0, 0, 0))
    img.paste(Image.new("RGB", (256, 16), (255, 0, 0)), (0, 0))
    resp = client.post("/v1/upscale", json={"image": png_b64(img), "scale": 2})
    assert resp.status_code == 200, resp.text
    out = Image.open(io.BytesIO(resp.content)).convert("RGB")
    assert out.size == (1024, 32)
    assert out.getpixel((480, 8)) == (255, 0, 0)
    assert out.getpixel((544, 8)) == (0, 0, 0)


@pytest.mark.skipif(
    os.environ.get("TAOS_IMAGE_EDIT_REAL_MODEL") != "1",
    reason="opt-in real-model smoke test (TAOS_IMAGE_EDIT_REAL_MODEL=1)",
)
def test_real_realesr_tiled_output_matches_full_frame(tmp_path):
    """With the tile margin at the network's receptive-field radius,
    a tiled run must agree with a full-frame run (CodeRabbit review
    on PR #5270: at a 16 px margin the seam pixels lose support)."""
    from image_edit.upscale import _OrtSession, _run_full, _run_tiled
    from image_edit.weights import ensure_weights

    settings = make_settings(tmp_path)
    path = ensure_weights(settings, REALESR)
    session = _OrtSession(path, 4)
    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:400, 0:512]
    photo = np.stack(
        [
            (x / 512 * 200 + rng.normal(0, 5, (400, 512))).clip(0, 255),
            (y / 400 * 180 + rng.normal(0, 5, (400, 512))).clip(0, 255),
            (((x + y) / 912) * 160 + rng.normal(0, 5, (400, 512))).clip(0, 255),
        ],
        axis=2,
    ).astype(np.uint8)
    diff = np.abs(
        _run_full(session, photo).astype(int) - _run_tiled(session, photo).astype(int)
    )
    assert int(diff.max()) <= 1


# ---- the tile-work limit (jaylfc review on PR #5270, 2026-12-31) -------


def test_upscale_over_tile_limit_refused_before_model_starts(tmp_path):
    # 768x512 needs ceil(768/256) x ceil(512/256) = 3 x 2 = 6 tiles,
    # over the configured 4-tile limit: the request is refused with
    # 413 and the model is never started -- the session factory is
    # not invoked and the session never runs.
    from image_edit.upscale import UpscaleEngine

    settings = make_settings(tmp_path, max_upscale_tiles=4)
    factory_calls = []
    session = FakeUpscaleSession()

    def factory():
        factory_calls.append(1)
        return session

    engine = UpscaleEngine(session_factory=factory, max_tiles=settings.max_upscale_tiles)
    client, _ = make_upscale_client(settings, engine=engine)
    source = png_b64(Image.new("RGB", (768, 512)))
    resp = client.post("/v1/upscale", json={"image": source, "scale": 2})
    assert resp.status_code == 413, resp.text
    assert "this picture is too large to upscale on this machine" in resp.json()["error"]
    assert factory_calls == []
    assert session.calls == 0


def test_upscale_engine_refuses_over_tile_limit_without_starting_session():
    from image_edit.upscale import UpscaleEngine, UpscaleTooLargeError

    factory_calls = []
    session = FakeUpscaleSession()

    def factory():
        factory_calls.append(1)
        return session

    engine = UpscaleEngine(session_factory=factory, max_tiles=1)
    with pytest.raises(UpscaleTooLargeError):
        engine.upscale(np.zeros((512, 512, 3), dtype=np.uint8), 2)
    assert factory_calls == []
    assert session.calls == 0


def test_upscale_tile_count_geometry():
    from image_edit.upscale import tile_count

    assert tile_count(384, 384) == 1  # at the threshold: one full-frame run
    assert tile_count(512, 512) == 4
    assert tile_count(768, 512) == 6
    assert tile_count(2048, 2048) == 64
    assert tile_count(256, 4096) == 16


def test_max_upscale_tiles_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES", "32")
    settings = Settings.from_env()
    assert settings.max_upscale_tiles == 32
    monkeypatch.setenv("TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES", "0")
    with pytest.raises(ValueError):
        Settings.from_env()

"""Image-edit service: decoding, limits and transparency of the erase input."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

# Importing the helpers puts services/image-edit on sys.path, so it comes first.
from image_edit_helper import (
    b64,
    image_and_mask,
    make_client,
    png_bytes,
)



def _png_header_only(data: bytes) -> bytes:
    """A PNG cut off inside IDAT: size is readable, pixels are not."""
    return data[:41]


def test_inpaint_rejects_undecodable_image(tmp_path):
    client = make_client(tmp_path)
    _, mask = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={"image": b64(b"this is not an image"), "mask": b64(png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_inpaint_rejects_invalid_base64(tmp_path):
    client = make_client(tmp_path)
    _, mask = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={"image": "!!!", "mask": b64(png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 400
    assert "base64" in resp.json()["error"]


def test_inpaint_rejects_undecodable_mask(tmp_path):
    client = make_client(tmp_path)
    pixels, _ = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={"image": b64(png_bytes(Image.fromarray(pixels))), "mask": b64(b"not a png")},
    )
    assert resp.status_code == 400
    assert "error" in resp.json()


def test_inpaint_rejects_mask_of_another_size(tmp_path):
    client = make_client(tmp_path)
    pixels, _ = image_and_mask()
    wrong_mask = np.zeros((80, 100), dtype=np.uint8)
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(png_bytes(Image.fromarray(wrong_mask))),
        },
    )
    assert resp.status_code == 400
    assert "mask" in resp.json()["error"]


def test_inpaint_rejects_oversized_upload(tmp_path):
    client = make_client(tmp_path, max_upload_bytes=64)
    pixels, mask = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 413
    assert "error" in resp.json()


def test_inpaint_rejects_image_over_dimension_limit(tmp_path):
    client = make_client(tmp_path, max_dimension=100)
    pixels, mask = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 413
    assert "error" in resp.json()


def test_inpaint_rejects_oversized_dimensions_before_loading_pixels(tmp_path):
    client = make_client(tmp_path, max_dimension=100)
    pixels, mask = image_and_mask()
    truncated = _png_header_only(png_bytes(Image.fromarray(pixels)))
    # Sanity: the header alone still reports the real dimensions.
    assert Image.open(io.BytesIO(truncated)).size == (200, 160)
    resp = client.post(
        "/v1/inpaint",
        json={"image": b64(truncated), "mask": b64(png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 413
    assert "dimensions exceed" in resp.json()["error"]


def test_inpaint_rejects_mismatched_mask_before_loading_mask_pixels(tmp_path):
    client = make_client(tmp_path)
    pixels, _ = image_and_mask(50, 50)
    wrong_mask = np.zeros((160, 200), dtype=np.uint8)
    truncated_mask = _png_header_only(png_bytes(Image.fromarray(wrong_mask)))
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(truncated_mask),
        },
    )
    assert resp.status_code == 400
    assert resp.json()["error"] == "mask size 200x160 does not match image size 50x50"


def test_inpaint_rejects_oversized_body_before_json_parsing(tmp_path):
    client = make_client(tmp_path, max_upload_bytes=1024)
    pixels, mask = image_and_mask(20, 20)
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(pixels))),
            "mask": b64(png_bytes(Image.fromarray(mask))),
            "unused": "x" * 30000,
        },
    )
    assert resp.status_code == 413
    assert "request body" in resp.json()["error"]


def test_inpaint_accepts_data_uri_payloads(tmp_path):
    client = make_client(tmp_path)
    pixels, mask = image_and_mask()
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": "data:image/png;base64," + b64(png_bytes(Image.fromarray(pixels))),
            "mask": "data:image/png;base64," + b64(png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 200


def test_inpaint_preserves_rgba_alpha_end_to_end(tmp_path):
    client = make_client(tmp_path)
    rng = np.random.default_rng(760)
    rgb = rng.integers(0, 256, size=(60, 80, 3), dtype=np.uint8)
    alpha = np.tile(np.linspace(0, 255, 80, dtype=np.uint8), (60, 1))
    rgba = np.dstack([rgb, alpha])
    mask = np.zeros((60, 80), dtype=np.uint8)
    mask[20:40, 30:50] = 255
    resp = client.post(
        "/v1/inpaint",
        json={
            "image": b64(png_bytes(Image.fromarray(rgba, mode="RGBA"))),
            "mask": b64(png_bytes(Image.fromarray(mask))),
        },
    )
    assert resp.status_code == 200
    result_image = Image.open(io.BytesIO(resp.content))
    assert result_image.mode == "RGBA"
    result = np.asarray(result_image)
    # Alpha is restored exactly, inside and outside the mask; RGB outside
    # the mask is untouched.
    assert np.array_equal(result[:, :, 3], alpha)
    outside = mask < 128
    assert np.array_equal(result[:, :, :3][outside], rgb[outside])


def test_inpaint_preserves_palette_transparency(tmp_path):
    client = make_client(tmp_path)
    indices = np.zeros((30, 40), dtype=np.uint8)
    indices[:, 20:] = 1
    image = Image.fromarray(indices, mode="P")
    palette = [0, 0, 0, 220, 30, 30] + [0, 0, 0] * 254
    image.putpalette(palette)
    image.info["transparency"] = 0
    mask = np.zeros((30, 40), dtype=np.uint8)
    resp = client.post(
        "/v1/inpaint",
        json={"image": b64(png_bytes(image)), "mask": b64(png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 200
    result = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGBA"))
    assert np.all(result[:, :20, 3] == 0)
    assert np.all(result[:, 20:, 3] == 255)


@pytest.mark.parametrize(
    "mode,key,other",
    [
        ("RGB", (255, 0, 255), (10, 120, 200)),
        ("L", 7, 180),
    ],
)
def test_inpaint_preserves_colour_key_transparency(tmp_path, mode, key, other):
    """A PNG can mark one colour as transparent (tRNS) without an alpha channel."""
    image = Image.new(mode, (40, 30), other)
    image.paste(key, (0, 0, 20, 30))
    buf = io.BytesIO()
    image.save(buf, format="PNG", transparency=key)
    reopened = Image.open(io.BytesIO(buf.getvalue()))
    assert reopened.mode == mode and "transparency" in reopened.info
    mask = np.zeros((30, 40), dtype=np.uint8)
    mask[10:20, 28:36] = 255  # erase in the opaque half only
    resp = make_client(tmp_path).post(
        "/v1/inpaint",
        json={"image": b64(buf.getvalue()), "mask": b64(png_bytes(Image.fromarray(mask)))},
    )
    assert resp.status_code == 200
    result = np.asarray(Image.open(io.BytesIO(resp.content)).convert("RGBA"))
    assert np.all(result[:, :20, 3] == 0)
    assert np.all(result[:, 20:, 3] == 255)

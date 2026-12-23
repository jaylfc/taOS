# image-edit service

A small standalone service that gives taOS a maintained, local
image-edit back end, replacing the archived IOPaint (issue #4491).
It is built in parts:

- **Part 1 (this code):** the service with erase only, CPU only.
- Part 2: the taOS adapter, catalog entry, manifest, installer and
  route wiring (existing IOPaint installs keep working throughout).
- Part 3: background removal and upscale endpoints.
- Part 4: GPU support.

## API

A clean taOS shape — not IOPaint's internals:

| Endpoint | What |
|---|---|
| `POST /v1/inpaint` | Erase the masked region. JSON body `{"image": <base64>, "mask": <base64>}` (a data-URI prefix is accepted); returns the result as PNG bytes at the input's dimensions. |
| `GET /health` | Liveness, plus device, thread count, and whether the weights are present / the model is loaded. |
| `GET /v1/models` | The models this service can run: id, op, licence, licence class, device, loaded state. |

The mask is a greyscale image the same size as the input; pixels
>= 128 are erased. Pixels outside the mask come back unchanged.

Errors are JSON `{"error": "..."}`: **400** for an undecodable image
or mask, invalid base64, or a mask whose size differs from the
image's; **413** for an upload or image dimension over the configured
limits; **503** when the model cannot run.

## Erase engine

LaMa (big-lama) on ONNX Runtime, CPU execution provider only. The
network is a fixed 512x512: the engine crops around the mask's
bounding box with context padding, pads the crop to a square,
resizes to 512x512, runs the model and pastes the result back into
masked pixels only.

The pinned weights are `Carve/LaMa-ONNX` `lama_fp32.onnx`
(208 MB, Apache-2.0 — licence re-checked on the model card when the
pin was written). URL and sha256 live in `image_edit/weights.py`;
the download is resumable (HTTP Range) and the hash is verified
before the first load, so a truncated or substituted file is never
loaded.

## Configuration

All settings come from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `TAOS_IMAGE_EDIT_MODEL_DIR` | `services/image-edit/models/` | Where the pinned weights live. |
| `TAOS_IMAGE_EDIT_THREADS` | half the logical CPUs | ONNX Runtime `intra_op_num_threads`. Deliberately not all cores, so the service cannot starve its host. |
| `TAOS_IMAGE_EDIT_MAX_UPLOAD_MB` | 20 | Per-payload decoded byte limit for image and mask. |
| `TAOS_IMAGE_EDIT_MAX_DIMENSION` | 8192 | Largest allowed image width/height in pixels. |
| `TAOS_IMAGE_EDIT_HOST` | `127.0.0.1` | Bind host for `python -m image_edit`. |
| `TAOS_IMAGE_EDIT_PORT` | `8091` | Bind port for `python -m image_edit`. |

## Run it

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m image_edit   # downloads + verifies weights on first erase
```

## Tests

The test suite lives with the main repo tests
(`tests/test_image_edit_service.py`) and drives this service through
its real FastAPI app with a fake ONNX session, so CI needs no model
download. One real-model test in the same file is opt-in
(`TAOS_IMAGE_EDIT_REAL_MODEL=1`) and is skipped in CI.

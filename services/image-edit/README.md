# image-edit service

A small standalone service that gives taOS a maintained, local
image-edit back end, replacing the archived IOPaint (issue #4491).
It is built in parts:

- **Part 1:** the service with erase only, CPU only.
- **Part 2 (this wiring):** the taOS adapter, catalog entry, manifest,
  installer into its own container, and route wiring (existing IOPaint
  installs keep working throughout). The route's adapter also uprights
  a picture that carries an EXIF orientation before sending it, so the
  picture and the mask drawn on the rotated view agree in size.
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
image's; **413** for a request body, upload or image dimension over
the configured limits (the body is limited while it is read, and
image dimensions are checked from the header before any pixels are
decoded); **503** when the model cannot run, or when too many erase
requests are already waiting (see below).

## Erase engine

LaMa (big-lama) on ONNX Runtime, CPU execution provider only. The
network is a fixed 512x512: the engine crops around the mask's
bounding box with context padding, pads the crop to a square,
resizes to 512x512, runs the model and pastes the result back into
masked pixels only. The input's alpha channel (including palette
transparency) is preserved end-to-end.

All blocking work runs in a worker thread, off the event loop, so
`/health` stays live during an erase. Erases are serialised: one
inference at a time (each takes ~1.1 GB), with at most
`TAOS_IMAGE_EDIT_MAX_WAITING` requests waiting; further requests
get a 503 asking the caller to try again shortly.

The pinned weights are `Carve/LaMa-ONNX` `lama_fp32.onnx`
(208 MB, Apache-2.0 — licence re-checked on the model card when the
pin was written). The URL pins the model repo's commit id rather
than `resolve/main`, so an upstream file change cannot break new
installs. URL and sha256 live in `image_edit/weights.py`;
the download is resumable (HTTP Range), a completed `.part` file
left by a stopped process is recovered, and the hash is verified
before the first load, so a truncated or substituted file is never
loaded.

## Configuration

All settings come from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `TAOS_IMAGE_EDIT_MODEL_DIR` | `services/image-edit/models/` | Where the pinned weights live. |
| `TAOS_IMAGE_EDIT_THREADS` | half the logical CPUs, minimum 1 | ONNX Runtime `intra_op_num_threads`. On a one-CPU host the default is that single CPU. This caps the inference thread pool; it does not reserve CPU for other processes. |
| `TAOS_IMAGE_EDIT_MAX_UPLOAD_MB` | 20 | Per-payload decoded byte limit for image and mask. |
| `TAOS_IMAGE_EDIT_MAX_DIMENSION` | 8192 | Largest allowed image width/height in pixels. |
| `TAOS_IMAGE_EDIT_MAX_WAITING` | 1 | Erase requests allowed to wait while one inference runs; further requests get a 503. |
| `TAOS_IMAGE_EDIT_HOST` | `127.0.0.1` | Bind host for `python -m image_edit`. Loopback only: any non-loopback address is refused, because the service has no login — unless the flag below says this bind is the service's own container. |
| `TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK` | unset | Set to `1` only by the service's container (its Dockerfile), where the service binds `0.0.0.0` so the published port can reach it and the installer publishes that port on the host's loopback only. Never set it for a direct run. |
| `TAOS_IMAGE_EDIT_PORT` | `30910` | Bind port for `python -m image_edit` (taOS range 30000-32767). |
| `ORT_DISABLE_TELEMETRY` | `1` (set by the service) | onnxruntime turns its maker telemetry ON by default since 1.29 (the version taOS pins is 1.32.0) and phones home over HTTPS once a model loads. The service sets this to `1` at import, before onnxruntime loads; a value you set stays (set `0` to keep the telemetry). See the upstream Privacy.md. |

## Run it

In its own container (how the Store installs it, via
`scripts/install-image-edit.sh` from the taOS checkout):

```sh
scripts/install-image-edit.sh   # builds taos-image-edit:0.1.0, runs the
                                # container on 127.0.0.1:30910, weights in
                                # the taos-image-edit-models volume
```

Directly, for development:

```sh
cd services/image-edit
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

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
- **Part 3 (first PR):** the background-removal endpoint (U2-Net), and
  idle unload: a model loaded on first use is dropped again after a
  quiet period, so a small host does not hold every model's memory at
  once.
- **Part 3 (second PR):** the upscale endpoint (Real-ESRGAN), with
  result-size limits refused before decoding.
- Part 4: GPU support.

## API

A clean taOS shape — not IOPaint's internals:

| Endpoint | What |
|---|---|
| `POST /v1/inpaint` | Erase the masked region. JSON body `{"image": <base64>, "mask": <base64>}` (a data-URI prefix is accepted); returns the result as PNG bytes at the input's dimensions. |
| `POST /v1/remove-bg` | Remove the background. JSON body `{"image": <base64>}`; returns the picture as RGBA PNG bytes at the input's dimensions, the subject kept and the background transparent. Listed in `/v1/models` only when the U2-Net weights are on disk. |
| `POST /v1/upscale` | Upscale 2x or 4x. JSON body `{"image": <base64>, "scale": 2\|4}` (scale defaults to 4); returns PNG bytes at scale times the input's dimensions, alpha preserved. A result over `TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION` is refused (413) from the header, before any pixel is decoded, and so is a picture needing more than `TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES` tiles of work. |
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
`/health` stays live during an erase. Inferences are serialised: one
at a time (each takes ~1 GB), with at most
`TAOS_IMAGE_EDIT_MAX_WAITING` requests waiting; further requests
get a 503 asking the caller to try again shortly.

## Background-removal engine

U2-Net on ONNX Runtime, CPU execution provider only. The network is
a fixed 320x320 saliency model: the engine resizes the picture,
standardises it the way the model's reference pipeline does, runs
the model and reads the first output as the subject map. The map
becomes the result's alpha channel; the RGB channels are the
input's, untouched. A picture that already carries transparency
keeps it: the result alpha is the model's map multiplied by the
input alpha, so removal never adds opacity the input did not have.

The U2-Net weights are the U-2-Net project's own release
(Apache-2.0), in the ONNX form the rembg project distributes from
its v0.0.0 release (176 MB), pinned by URL + sha256 in
`image_edit/weights.py` like the erase weights. The service lists
the model in `/v1/models` only when the weights are really on disk;
`python -m image_edit` fetches them in the background at startup
(once per weights volume), and the endpoint still fetches them
lazily if a request arrives first.

Every model loads on first use and is unloaded again after
`TAOS_IMAGE_EDIT_UNLOAD_AFTER_SECONDS` of quiet, so the service
holds at most the models in active use.

The pinned weights are `Carve/LaMa-ONNX` `lama_fp32.onnx`
(208 MB, Apache-2.0 — licence re-checked on the model card when the
pin was written). The URL pins the model repo's commit id rather
than `resolve/main`, so an upstream file change cannot break new
installs. URL and sha256 live in `image_edit/weights.py`;
the download is resumable (HTTP Range), a completed `.part` file
left by a stopped process is recovered, and the hash is verified
before the first load, so a truncated or substituted file is never
loaded.

## Upscale engine

Real-ESRGAN (realesr-general-x4v3, the SRVGGNetCompact network) on
ONNX Runtime, CPU execution provider only. The network is a fixed 4x
with dynamic input dimensions; a 2x result is the 4x output halved
with a Lanczos downscale. Inputs over 384 px run in 256 px tiles with
a 34 px context margin (the network's receptive-field radius), only
each tile's core kept. Only the inference is tile-sized: the result
buffer is allocated whole, at the result's dimensions, in
`image_edit/upscale.py` — for a 2x request the tiles are downscaled
into that 2x buffer, so the full 4x intermediate is never assembled,
but the 2x result itself is. The input's alpha channel is resized
alongside and preserved.

The work is bounded as well as the result size. Before the model is
started — from the image header, before any pixel is decoded — the
service counts the tiles the picture needs (one full-frame run at or
under 384 px; above that, ceil tiles of 256 px per axis) and refuses
a picture over `TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES` with a 413
("this picture is too large to upscale on this machine"). The default
limit is 64 tiles, which a square picture reaches at 2048x2048
(8x8 tiles; a 4096x1024 picture is also 64). Measured on Forge
(Intel Xeon E5-2697 v2, a plain CPU; onnxruntime 1.32.0, 12 threads,
2026-12-31): a 1024x1024 picture (16 tiles) took 13.2 s at 2x and
14.1 s at 4x, and the 2048x2048 default-limit picture took 62.9 s
at 2x — comfortably inside the controller's 300 s timeout, with the
margin there for slower hosts and for decoding and PNG encoding
around the inference.

The weights are bundled with the service (4.9 MB): they were exported
from the official Real-ESRGAN release weights (BSD-3-Clause) by the
pinned build step in `tools/export_realesr_onnx.py` — torch is needed
for that step only, never in the service — and are pinned by sha256
in `image_edit/weights.py` like the downloaded weights; the service
verifies the hash before loading them, and lists the model in
`/v1/models` whenever the bundle is present.

## Configuration

All settings come from the environment:

| Variable | Default | Meaning |
|---|---|---|
| `TAOS_IMAGE_EDIT_MODEL_DIR` | `services/image-edit/models/` | Where the pinned weights live. |
| `TAOS_IMAGE_EDIT_THREADS` | half the logical CPUs, minimum 1 | ONNX Runtime `intra_op_num_threads`. On a one-CPU host the default is that single CPU. This caps the inference thread pool; it does not reserve CPU for other processes. |
| `TAOS_IMAGE_EDIT_MAX_UPLOAD_MB` | 20 | Per-payload decoded byte limit for image and mask. |
| `TAOS_IMAGE_EDIT_MAX_DIMENSION` | 8192 | Largest allowed image width/height in pixels. |
| `TAOS_IMAGE_EDIT_MAX_RESULT_DIMENSION` | 8192 | Largest allowed width/height of an upscale result; refused from the header before decoding. |
| `TAOS_IMAGE_EDIT_MAX_UPSCALE_TILES` | 64 | Most tiles of work one upscale may need (see the upscale engine section: the default is a 2048x2048 picture, measured at 62.9 s at 2x on a plain CPU); over the limit is refused with a 413 from the header, before the model starts. |
| `TAOS_IMAGE_EDIT_MAX_WAITING` | 1 | Requests allowed to wait while one inference runs; further requests get a 503. |
| `TAOS_IMAGE_EDIT_UNLOAD_AFTER_SECONDS` | 300 | Quiet period after which a loaded model is unloaded, giving its memory back. `0` keeps models loaded. |
| `TAOS_IMAGE_EDIT_HOST` | `127.0.0.1` | Bind host for `python -m image_edit`. Loopback only: any non-loopback address is refused, because the service has no login — unless the flag below says this bind is the service's own container. |
| `TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK` | unset | Set to `1` only by the service's container (its Dockerfile), where the service binds `0.0.0.0` so the published port can reach it and the installer publishes that port on the host's loopback only. Never set it for a direct run. |
| `TAOS_IMAGE_EDIT_PORT` | `30910` | Bind port for `python -m image_edit` (taOS range 30000-32767). |
| `ORT_DISABLE_TELEMETRY` | `1` (set by the service) | onnxruntime turns its maker telemetry ON by default since 1.29 (the version taOS pins is 1.32.0) and phones home over HTTPS once a model loads. The service sets this to `1` at import, before onnxruntime loads; a value you set stays (set `0` to keep the telemetry). See the upstream Privacy.md. |

## Run it

In its own container (how the Store installs it, via
`scripts/install-image-edit.sh` from the taOS checkout):

```sh
scripts/install-image-edit.sh   # builds taos-image-edit:0.3.0, runs the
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
(`tests/test_image_edit_service.py`, with the part-3 tests in
`tests/test_image_edit_part3.py`) and drives this service through
its real FastAPI app with a fake ONNX session, so CI needs no model
download. The real-model tests in those files are opt-in
(`TAOS_IMAGE_EDIT_REAL_MODEL=1`) and are skipped in CI.

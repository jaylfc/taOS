### Added

- **GPU grants for Docker apps and ComfyUI control routes (tsk-bti3lk)**: a manifest `install.gpu` block now reserves a GPU for a Docker-installed app, either any one card (default) or a specific card by index or UUID, in the generated compose file and in `docker run --gpus`. Set `TAOS_GPU_DEVICE_<APP_ID>` (for example `TAOS_GPU_DEVICE_COMFYUI=0`) to pick the card without editing the manifest. Apps with no `gpu` block still get no GPU. The catalog ComfyUI now requests a GPU. The ComfyUI client gains `free()` (calls `/free`, then polls `/system_stats` and reports whether VRAM was actually released), `interrupt()` and a `/ws` progress iterator.

### Fixed

- **Catalog ComfyUI image tag (tsk-bti3lk)**: `ghcr.io/ai-dock/comfyui:0.3.0` does not exist, so the Docker install failed at pull. It is now pinned to `v2-cuda-12.1.1-base-22.04-v0.2.7` (ComfyUI v0.2.7, which serves `/free`, `/interrupt` and `/system_stats`).

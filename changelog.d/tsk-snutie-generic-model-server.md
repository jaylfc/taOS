### Added

- Generic model-server GPU jobs: a queued job can now declare `llama-server`, `dexter`, `tts` or
  `python-server` with `model_files` (each with `url`/`sha256`/`filename`), `gpu_id`, `vram_mb`,
  `port_range`, `command`, `health_url` and a `payload`. The broker downloads and SHA-verifies the
  files before leasing a card, starts the server pinned to the leased GPU via `CUDA_VISIBLE_DEVICES`,
  polls `health_url`, runs the payload, and cleanly stops the server and removes its staged mounts
  and port proxy even when the workload fails or the server never becomes healthy.

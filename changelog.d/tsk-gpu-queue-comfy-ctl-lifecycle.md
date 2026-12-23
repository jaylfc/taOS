### Added

- **GPU queue: ComfyUI server lifecycle through comfy-ctl.** ComfyUI cannot start while Strata holds the card and `/free` leaves the CUDA context behind, so the broker now starts the ComfyUI server after Strata is unloaded and stops it, confirming the card is back at its pre-job baseline, before Strata reloads. A failed stop still reloads Strata and is noted on the job. New stdlib-only sidecar `tinyagentos/engine_ctl/comfy_ctl.py` (Bearer token from a 0600 file, same contract shape as strata-ctl). The ComfyUI engine entry gains `ctl_url` and `ctl_token_secret`.
- **Chat waits out an engine hold.** A model-gateway chat request for an engine the GPU broker holds (503 `engine_held`) waits and re-checks (at most every 10 s, capped at the request timeout) instead of failing over.

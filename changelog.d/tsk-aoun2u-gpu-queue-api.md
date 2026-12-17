### Added

- **GPU queue API for the taOStask app** - with `TAOS_GPU_QUEUE=on` the controller now serves `GET /api/gpu/jobs` (your jobs, or everyone's as admin, with band, priority, position, card, engine, model and timings), `POST /api/gpu/jobs/{id}/bump` (new band or priority; band 0 only for the person waiting live on their own task), `DELETE /api/gpu/jobs/{id}`, `GET /api/gpu/devices` (memory, memory reserved for the task moving in, resident engines, holder), the `GET /api/gpu/stream` live feed, and `GET/PUT /api/gpu/queue/config`. Same verbs in `taosctl gpu jobs|bump|devices|config`.
- The queue now runs waiting jobs in band order with priority, per-person turns and aging (never into band 0), and every bump, aging step and settings change is recorded as a queue event.

### Changed

- Engine lifecycle events are generic `engine_starting|ready|stopping|stopped|stop_failed` with the engine's display `label` from the registry (`label:` on a `gpu_engines` entry); they replace `comfy_*`. Placement reasons and job errors use the same label instead of fixed engine names. The default image engine is the first image-kind engine in the registry.

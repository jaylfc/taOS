# GPU placement and the GPU queue

Which graphics cards an app, engine or model may use, how much RAM it may hold,
and how the GPU queue (`TAOS_GPU_QUEUE=on`) orders and shows the work.

## Placement

- Set per subject with `taosctl gpu placement get|set|clear|list --kind app|engine|model`,
  or `PUT /api/gpu/placement/{kind}/{id}` (admin only).
- A model's pin and RAM cap are checked together with its engine's and its app's before the model loads.
- An image job whose placement allows no usable card fails at once with a plain reason, for example
  `Image engine is limited to card B, but its engine runs on card A` (names come from the
  engine's registry `label` and the card names the probe reports).
- If the allowed card is only busy, the job waits with status `blocked`; the reason is in
  `GET /api/gpu/queue/events?job_id=`.
- `DELETE /api/images/jobs/{job_id}` (or `DELETE /api/gpu/jobs/{job_id}`) cancels a queued or
  blocked job (the owner or an admin).

## Engines

Engines come from `gpu_engines` in the controller config; nothing assumes a vendor, a card
count or a particular engine. Each entry may set `label:`, the name people see in events,
reasons and the taOStask app (defaults to the engine's `name`). `gpu_image_engine` picks the
image engine (default: the first image-kind engine). With no card readable (CPU only, or a
probe the host lacks) `GET /api/gpu/devices` answers `probe_available: false`, not zero cards.

Engine lifecycle events are generic: `engine_starting`, `engine_ready`, `engine_stopping`,
`engine_stopped`, `engine_stop_failed`, each with `detail.engine` and `detail.label`. They
replace `comfy_*`, which the taOStask app still accepts.

## Order of the waiting line

Bands, lowest first: 0 a person waiting live on their own task, 1 work a person is watching
(the default for chat requests), 2 app requests, 3 agent background, 4 maintenance. Within a
band: priority (lower first, may be negative), then people take turns, then arrival.

- Only the job's own person, signed in to a live session, may put a job in band 0. Agents,
  host tokens and admins acting on someone else's job get 403.
- A waiting job moves up one band every `aging_after_s` (band 4 waits
  `aging_after_maintenance_s` for its first step) and never ages into band 0.
- Past `max_wait_s` a job goes ahead of every band but band 0.
- Every bump, aging step and settings change is written as a queue event.

## API and CLI (the taOStask app reads the same)

| Call | CLI | What |
| --- | --- | --- |
| `GET /api/gpu/jobs?state=&limit=&include_history=` | `taosctl gpu jobs [--state] [--limit]` | Your jobs (admins: all) with band, aged, priority, position, card, engine, model, requester, timings |
| `POST /api/gpu/jobs/{id}/bump` `{band?, priority?}` | `taosctl gpu bump <id> [--band] [--priority]` | Move a waiting job (own, or any as admin); 409 once it started |
| `GET /api/gpu/devices` | `taosctl gpu devices` | Per card: memory, `reserved_mb` for the task moving in, `holder_job_id`, `resident` engines |
| `GET /api/gpu/stream` | | SSE: `devices`, `event`, `job`, `config` frames (your jobs only, unless admin) |
| `GET/PUT /api/gpu/queue/config` | `taosctl gpu config get` / `set --max-wait-s ...` | Aging, max wait, bundle caps, baseline margin, image engine (PUT is admin only) |

Bundle caps (`bundle_max_jobs`, `bundle_max_s`) are stored and shown; the broker does not
bundle jobs yet.

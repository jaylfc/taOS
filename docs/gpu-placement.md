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

## Engines on a cluster worker

A controller with no graphics card (for example an ARM board) can run the GPU queue for engines on a
paired cluster worker. Give each engine in `gpu_engines` the worker's name:

```yaml
- name: <engine>
  kind: comfyui
  url: <engine URL the controller can reach>
  gpu: "0"
  worker: <cluster worker name>
```

- The broker then reads that worker's cards from its heartbeat (one row per card, sent every 5 s)
  instead of this host's `nvidia-smi`. Engines without `worker` keep using this host's probe.
  The name matches the registered worker whatever its case (`GPU-Box` finds `gpu-box`).
- All engines of the queue must be on one host. A mix (two workers, or a worker and this
  controller) refuses when the broker is built, with an error naming both hosts.
- A worker reading older than `gpu_queue_timings.worker_sample_max_age_s` (default 15 s, three
  heartbeats) counts as unknown, never as an empty card. The job waits with status `blocked`
  and a reason such as `worker <name> has not reported its cards for 95 s`. A worker that is
  not registered with the cluster fails the job at once. A worker that has not sent its cards yet
  (just after a restart, or an older worker build), or whose card probe stopped answering, also
  keeps the job waiting, with `worker <name> has not reported its cards yet`; cancel it if that
  worker will not report.
- A card the worker cannot measure keeps the job waiting (`worker <name> cannot measure card
  <id>`) when it is a leasable GPU, so a job pinned to it is never refused for good. A card with
  no lease class (an integrated GPU, for example) is left out of the reading.
- `gpu: "<n>"` and placement pins match a worker card by uuid or by its index within its vendor.
  On a worker with cards from two vendors, pin by uuid: both vendors have a card `0`.
- Waits that follow an action (the card freeing after an unload, the card returning to its
  baseline after the image engine stops) only accept a reading taken after that action, and the
  pre-job baseline is read after the unloads too.
- Each event's VRAM sample records its `source`: `local` or the worker name.
- How the controller reaches the engine endpoints on the worker is configured by URL. A URL of the
  form `taos-worker://<worker>/<service-id>` goes over that worker's link (the one websocket the
  worker keeps open to this controller, see `docs/agent-coordination.md`, "Cluster worker link"),
  so the worker needs no listener, tailnet or LAN route. Every adapter, the ComfyUI client and the
  gateway use one client factory (`make_http_client`), so no other setting changes. A call while
  the worker's link is down fails within the connect timeout with `WorkerUnreachable` naming the
  worker; a link that drops fails every call in flight at once. Link state is separate from the
  30 s heartbeat offline mark. Until the worker service gate lands, a worker answers 404 for every
  service, so plain URLs remain the working setup today.

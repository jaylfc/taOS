# GPU placement and the GPU queue

Which graphics cards an app, engine or model may use, how much RAM and graphics memory it may hold,
and how the GPU queue (`TAOS_GPU_QUEUE=on`) orders and shows the work.

## Placement

- Set per subject with `taosctl gpu placement get|set|clear|list --kind app|engine|model`,
  or `PUT /api/gpu/placement/{kind}/{id}` (admin only). The body is
  `{gpus, ram_limit_mib, vram_budget_mib}` and replaces the row, except that leaving `vram_budget_mib`
  out keeps the stored budget (`null` lifts it), so a client that predates the budget never clears one.
  Any other field is refused with 422, never dropped.
- A model's pin and RAM cap are checked together with its engine's and its app's before the model loads.
- `vram_budget_mib` (graphics memory budget, any kind): a job whose memory estimate is over the budget of
  its engine, model or app is refused at once, for example
  `Image maker has a graphics memory budget of 4096 MiB, but this job needs 8192 MiB`. A job whose
  estimate is unknown is refused too when a budget is set (unknown is never read as zero).
- Which settings are applied, per kind (`enforcement` in `GET /api/gpu/subjects`, from
  `ENFORCED` in `gpu_broker/placement_resolve.py`): cards and the VRAM budget for apps, engines and
  models; the RAM cap only for models. Placement applies to work the GPU queue admits (image jobs
  today), so only the engine a job runs on is read: an engine of another kind (a chat engine behind
  `strata-ctl`) has `enforced` all false on its row. A face offers only what is applied.
- An image job whose placement allows no usable card fails at once with a plain reason, for example
  `Image engine is limited to card B, but its engine runs on card A` (names come from the
  engine's registry `label` and the card names the probe reports).
- If the allowed card is only busy, the job waits with status `blocked`; the reason is in
  `GET /api/gpu/queue/events?job_id=`.
- A card under a VRAM lease is busy too: admission never starts a job on a card another worker has
  leased, so the job waits with `blocked` and the event names the lease (`card X is reserved for a
  VRAM claim until <time>`). When the lease is released, expires or is force-released the queue is
  woken and the job is admitted on the first card that is free; a claim never stops a job already
  running on the card (it refuses instead). The lease is internal: the job only sees the wait and the
  reason, never the lease holder or adapter.
- `DELETE /api/images/jobs/{job_id}` (or `DELETE /api/gpu/jobs/{job_id}`) cancels a queued or
  blocked job (the owner or an admin).

## The engine's gpu and placement combine

An engine's `gpu` (the card its server starts on) is a hard constraint, not a
preference. The broker intersects the engine's configured card with the stored
placement (model -> engine -> app), so a job only runs on a card every layer allows:

- Placement left `any`: the engine runs on its configured `gpu` card.
- A placement that excludes the engine's card: the job fails at once with a plain
  reason naming both, e.g. `ComfyUI is limited to RTX 3060, but its engine runs on
  RTX 3090`. The engine never starts on a card it was not configured for.
- A configured card that is not present: refused at once, naming it.

This applies to every engine kind, including a comfy-ctl ComfyUI whose server is
started per job: comfy-ctl starts it on the configured card only, so placement
`any` no longer lets it land on a free card the container cannot see.

## Subjects: what can be placed

`GET /api/gpu/subjects[?kind=]` (`taosctl gpu subjects`) lists, without starting the queue or calling any
engine, so it answers with the queue off and with no card:

- every engine in `gpu_engines` (name, `label` as `name`, its `engine_kind`);
- every installed app whose manifest asks for a graphics card (a docker `gpu` block, a container `gpu` of
  `optional` or `required`, or a `gpu` requirement);
- every known model: model files downloaded on this controller (accelerator-only formats left out), the
  models the GPU queue has run, and any model with a stored placement.

Each subject has `placement` (`gpus: "any"` and null limits when nothing is stored), `stored`, `sources`,
`enforced`, `restart` (`supported`, `reason`) and `host`: `{kind: controller | worker, name, host_id}` (an
engine's `worker:` names the worker; `host_id` stays null until the cluster has an immutable node id), or
null when taOS cannot tell where it lives. `unknown` names a source that could not be read (for example a
malformed `gpu_engines`), so it is never shown as an empty list. No engine URL or secret name is returned.
Model ids are the names the queue looks placement up by (an image engine's checkpoint name); a downloaded
file is listed by its file name.

## Restarting an engine

`POST /api/gpu/subjects/engine/{id}/restart` (admin; `taosctl gpu restart <engine>`) reloads an engine through
its ctl. It reloads the engine where it already runs: no card is passed to the ctl, so it does not move
a resident engine to another card. It needs the GPU queue on and goes through the engine's ctl only:

- an engine whose `url` is its ctl (`strata-ctl`): unload, load, wait for ready, with one holder for both
  calls. A load that fails after the unload is a 502 that says the engine was stopped;
- an engine whose server a `ctl_url` starts per job: a server left running is stopped and never started
  again; the next job starts it on a card its placement allows (`restarted: false` when it was not running).

The engine's card (every card, for a per-job server) is held for the restart, so queued jobs wait behind it.
A 409 with a plain reason when the engine has no ctl, its card or the engine is in use by a job, it is held
by a holder this controller has no record of (another controller, a hand call: never overridden), its card
is not present or unreadable, the queue is off, or the ctl refuses. A hold left by a finished job of this
queue is taken over. A 409 from the ctl while it reads
`loading` or `unloading` is waited out (up to `ready_timeout_s`), not reported as a failure.

## Engines

Engines come from `gpu_engines` in the controller config; nothing assumes a vendor, a card
count or a particular engine. Each entry may set `label:`, the name people see in events,
reasons and the taOStask app (defaults to the engine's `name`). `gpu_image_engine` picks the
image engine (default: the first image-kind engine). With no card readable (CPU only, or a
probe the host lacks) `GET /api/gpu/devices` answers `probe_available: false`, not zero cards.

An entry may also say what one job takes. Each figure is optional and replaces only its own default:

```yaml
- name: <engine>
  kind: comfyui
  url: <engine URL>
  memory_mib: 4096   # graphics memory one job needs (default for comfyui: 8192)
  load_s: 10         # seconds to load the model (default for comfyui: 15)
  run_s: 30          # seconds one job runs (default for comfyui: 45)
```

A card with less memory in total than `memory_mib` gets no job, so set it when a small model runs on a
small card. The seconds set how long other engines are asked to stay unloaded. `memory_mib` is a whole
number above 0, the seconds are 0 or more; anything else is a config error.

Engine lifecycle events are generic: `engine_starting`, `engine_ready`, `engine_stopping`,
`engine_stopped`, `engine_stop_failed`, each with `detail.engine` and `detail.label`. They
replace `comfy_*`, which the taOStask app still accepts.

## Render jobs

An engine of kind `blender` renders frames from a `.blend` file. It is its own
engine kind: an image job never goes to it and a render never goes to ComfyUI.

```yaml
- name: blender
  kind: blender
  url: <blender-ctl base URL>
  token_secret: <secret holding blender-ctl's Bearer token>
  gpu: "0"          # card index or UUID; "none" renders on the processor and unloads nothing
```

**Setting it up is not yet automatic.** The Store cannot install an engine next to a card yet,
so it does not offer Blender; `app-catalog/services/blender/release.yaml` records the release,
its address, checksum, licence and sizes. Until that install path exists, `blender-ctl`
(`tinyagentos/engine_ctl/blender_ctl.py` and `render_in_blender.py`) is run beside a Blender
folder of its own with bubblewrap, a token file of mode 0600, and the entry above.

| Call | CLI | What |
| --- | --- | --- |
| `POST /api/gpu/render-jobs?first=1&last=250` (the body is the `.blend` file) | `taosctl gpu render submit SCENE.blend --frames 1-250` | query: `first`, `last`, `width`, `height`, `samples`, `format` (png or exr), `memory_mib`, `max_run_s`, `app`; answers 202 with the job id |
| `GET /api/gpu-queue/jobs/{id}` | `taosctl gpu render status <id>` | Status, `frames_done` of `frames_total`, every event, one artifact per finished frame |
| `GET /api/gpu-queue/jobs/{id}/artifacts/{name}` | `taosctl gpu render fetch <id> --out DIR` | A finished frame, also while the rest still renders |
| `DELETE /api/gpu/jobs/{id}` | `taosctl gpu render cancel <id>` | Stops it, also while it renders, and the engines come back |

- A person sees their own renders (an admin all); an agent needs the `gpu_render` right and sees
  only its own. Anybody else gets 404. A person's render is band 1, an agent's band 3.
- **The card.** As for a picture: exclusive engines on the card are unloaded and held, the render
  runs, and they are loaded again, also after a failure, a cancel or the time limit.
- **Turns.** A turn lasts at most `render_turn_s` (default 1200; a change applies from the next time
  the render takes a card). Then, only if somebody waits for
  the card, it is given back and the render goes to the back until they have started. It continues
  at the first missing frame, also after a controller restart. A single frame that takes longer
  than a turn fails the job; raise `render_turn_s` for such scenes.
- **Limits.** `max_run_s` (default 3600) is rendering time over all turns, set per job on submission
  (`--max-run-s` or the `max_run_s` query parameter). Queue-wide settings `render_turn_s`
  (default 1200) and `render_max_scene_mb` (default 2048) are configured with
  `taosctl gpu config set` or `PUT /api/gpu/queue/config`. A film is at most 100,000 frames,
  numbered up to 1,048,574.
- **The upload** is not a multipart form. The request body is the scene, written straight into the
  job's folder (never through `/tmp`) and counted as it arrives; the caller, the settings and a
  declared size are checked first. A scene that is too large or arrives only partly leaves nothing
  behind. A frame from the engine that is far larger than its width and height allow fails the job.
- **An engine that does not answer** is asked again for up to 60 s before the job fails; cancel and
  the longest run time still count in that time. An error answer fails the job at once, and so does
  an engine that comes back without the render (it was restarted).
- **If the controller dies**, `blender-ctl` stops the render by itself at the end of the turn,
  before the hold on the unloaded engine runs out and that engine loads again.
- **A scene is treated as hostile.** Blender runs inside bubblewrap with no network, a read-only
  system, one writable folder (the job's own), an empty environment and the file's scripts switched
  off. Without bubblewrap no scene is run at all. Everything the scene uses must be packed into the
  file (images, sounds, fonts, caches; linked libraries are refused).
- Scenes and frames stay under the controller's data folder (`gpu-queue-results/render/<id>/`);
  nothing deletes them.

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
  30 s heartbeat offline mark. The worker gate forwards an allowlisted call to the
  engine on that host. A service the worker does not host still answers 404.

## Worker-hosted services (worker link gate)

- A worker reads one JSON file per service from its services directory (mode 0600)
  and picks up a file that was added, edited or removed on the next heartbeat, with
  no restart. The id is `svc-` plus 1 to 60 characters from `a-z`, `0-9` and `-`.
  Two files with the same id: the first name in sorted order is the one that counts.
- The file names the kind, the capabilities, the cards, and where the engine listens:
  a loopback `http` URL (host exactly `127.0.0.1`, `localhost` or `::1`, with a port,
  no user and no path beyond `/`) or a unix socket. An optional `ctl` block has its
  own address, parsed the same way, and the only `hold_grace_s`. A manifest allowlist
  can only drop pairs the kind already allows. Each entry is an object with `method`
  and `path`. A service with no `ctl` answers 403 for every `/engine/` path.
- `comfyui` allows the image API plus the control calls, and its safe action is unload.
  `comfy-ctl` allows the control calls and unloads. `strata-ctl` allows the control
  calls and its safe action is load (its address is the control point).
  `openai-compatible` allows GET `/v1/models` and POST under `/v1/` only. Any other
  kind allows nothing.
- Calls under `/engine/` go to `ctl.local`. Every other call goes to `local`. The worker
  reads the control token on the machine and does not send it over the link. Load, unload
  and renew need a JSON object with a holder of at most 200 characters. The worker prefixes
  that holder with the controller pin, and it reads the pin when the call arrives (the pin
  can be written after the worker starts). With no pin those three calls answer 409.
  The holder is recorded only after the control point answers 2xx, and it is forgotten
  after a successful safe action for that kind (`comfyui` or `comfy-ctl` unload, or
  `strata-ctl` load). GET `/engine/status`
  shows the holder with this worker's own prefix removed, so the controller can look the
  job up. A holder that carries a different prefix is left unchanged.
- If the link goes down, the gate keeps one task. Each service waits its own
  `ctl.hold_grace_s`, then runs that kind's safe action. The action counts as done only
  when the control point answers 2xx. Otherwise the worker tries again after 5 seconds,
  then 10, 20, and so on, capped at 60. A 409 whose operation is `loading` waits and
  retries the same way. One service failing does not stop the others. The task is
  cancelled when the link is up again, and it stops with the worker agent.
- A compressed answer is unpacked before it is forwarded, and the `content-encoding`
  header is not passed on. An engine that cannot be reached answers 502, a call that
  exceeds its time limit answers 504, and a control token file that cannot be read
  answers 503. Those messages name neither a path, an address, nor the token.
- Heartbeats carry `services: [...]` (no paths, no tokens). A failure while reading the
  services directory does not stop the heartbeat. The controller
  upserts them into `cluster_services` (`taos-worker://<worker>/<id>`), refuses
  a worker overwriting another worker's `svc-` id, marks missing services
  offline after 3 missed heartbeats, and marks all of a worker's services
  offline when the worker goes offline. Broker adapters for worker image/ctl
  records are reconciled live (add/update/remove) without restart: a service that
  disappears, or a worker that starts draining, updating or yields, takes no new image
  jobs while leaving any picture already being made to finish cleanly before the adapter
  is removed. The worker does its part: it keeps the route of a removed service that is
  still at work, but only for reading results, cleaning up, and the job that already
  holds the engine. A picture names its job with the `X-Taos-Holder` header, which the
  worker checks and does not pass on. Three minutes after the last request that route is
  gone too; while the link to the controller is down it stays until the engine has been
  released, however long the grace is. On controller startup all persisted service records begin offline
  (keeping any `label_override`) until a fresh heartbeat arrives; revoking or
  blocking a worker cleans up its services regardless of its prior status. Services with
  no cards stay record-only and multi-card services are refused with a log line
  until the broker supports card sets; `taos-worker://` ctl adapters send no
  controller-side Authorization (the gate adds it).
- `taosctl cluster services` lists records; `taosctl cluster services rename <id> <name>` renames one (empty name clears the override).

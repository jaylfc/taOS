# GPU placement

Which graphics cards an app, engine or model may use, and how much RAM it may hold.

- Set per subject with `taosctl gpu placement get|set|clear|list --kind app|engine|model`,
  or `PUT /api/gpu/placement/{kind}/{id}` (admin only).
- A model's pin and RAM cap are checked together with its engine's and its app's before the model loads.
- An image job whose placement allows no usable card fails at once with a plain reason, for example
  `ComfyUI is limited to RTX 3060, but its engine runs on RTX 3090`.
- If the allowed card is only busy, the job waits with status `blocked`; the reason is in
  `GET /api/gpu/queue/events?job_id=`.
- `DELETE /api/images/jobs/{job_id}` cancels a queued or blocked job (the owner or an admin).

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
- How the controller reaches the engine endpoints on the worker is configured by URL as before.

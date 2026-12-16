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

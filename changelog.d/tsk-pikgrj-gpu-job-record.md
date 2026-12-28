### Added
- GET `/api/gpu-queue/jobs/{id}` and `/api/gpu-queue/jobs/{id}/artifacts/{name}` are now owner-or-admin: another signed-in person gets 403 and an unknown id 404 (both routes).
- The job record is now filled by real broker runs: `hold_timeline` is built from the broker's event rows (first time of each recorded state), `gpu_id` comes from the job's `device`, and `lease_id` is null because no lease is recorded on a job until the single GPU ledger exists.
- `result_artifacts[].path` is gone (host paths are never exposed); `name` and the download `url` stay, with the file name URL-encoded.
- `taosctl gpu-queue status <job_id>` and `GET /api/gpu-queue/jobs/{id}` show the structured record; the module comment no longer names our own setup container.
- Tests submit a job through the broker with a fake engine and read it back from the API, covering owner/admin/foreign/unknown on both routes and no host path in the answer.

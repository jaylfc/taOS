### Added

- Cluster worker link: a paired worker keeps one signed websocket open to its controller, and the controller reaches that worker's engines and services through it as `taos-worker://<worker>/<service-id>/...` URLs. Works behind NAT and without a tailnet; the worker opens no listener and reconnects with backoff (reset only after a link stays up 30 s). The upgrade is signed with the pairing key and refuses replays; the controller proves its hub identity inside the session, over a nonce bound to that link and the pairing key, against the fingerprint the worker pinned at pairing. The worker in turn answers a fresh per-link challenge from the controller with a pairing-key MAC, so a replayed upgrade never gets a link, even after a controller restart. Bodies travel in frames of at most 64 KiB with per-stream flow control, cancel and size bounds; a worker that breaks the frame rules has its stream failed or its link closed, never growing the controller's memory. Engine adapters, the ComfyUI client and the LLM gateway share one outbound client that understands these URLs. Every service answers 404 until the worker service gate lands.

### Changed

- Revoking or blocking a cluster worker now also closes its live worker link.
- The Strata engine adapter and the ComfyUI adapter's status and checkpoint-list calls report a worker with no live link as unreachable, naming the worker (`WorkerUnreachable`), instead of a generic engine error. comfy-ctl calls still surface it as a comfy-ctl error, and the ComfyUI client's generate and free stay fail-soft.

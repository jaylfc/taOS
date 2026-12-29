### Fixed

- A cluster worker that misses one heartbeat window no longer silently drops the
  GPU leases on it. A long job's reservation now survives the brief offline
  blip and keeps its lease until the lease's own expiry, so the next renew...[truncated]

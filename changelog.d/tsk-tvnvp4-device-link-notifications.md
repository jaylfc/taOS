### Added

- Controller-to-controller notification mirroring (`device-link` v1): paired peer link with per-device Ed25519 signing keys, PQ-ready versioned envelopes with strict per-endpoint domain separators, default-off send/receive opt-in toggles, durable SQLite outbox (cap 200 items / 24 h, batch 20 / 2 s), `POST /api/device-link/v1/notifications`, `POST /api/device-link/v1/notifications/state` (dismiss-once-clears-everywhere with pinned pending-consent handling), Settings API + CLI, and 7-day auto-archive of mirrored rows.

### Added

- Worker `kind` field: `headless` (compute-only) or `desktop` (has UI/file-sync), recorded at registration and pairing, shown in the Cluster app, and editable by the owner only.
- `install-worker.sh` detects a graphical session (display manager or `taos-desktop-session` installed) and proposes `desktop` at pairing; the owner confirms.
- Desktop workers are file-sync members by default (join the owner's sync set with the primary home as source, smart cache locally). Headless workers are not enrolled by default.
- Desktop workers expose their desktop surfaces to the cluster (notifications and approvals toasts land there, per the cluster approvals spec P1/P4), while headless workers never show UI.
- `kind` persisted and returned in API responses; only an owner session can change it (agent and device bearers get 403).
- A `sync_set` membership record added to the worker registry: `sync_set=1` for desktop workers (members), `sync_set=0` for headless workers (non-members). Reference the file-sync cards for the full sync engine.

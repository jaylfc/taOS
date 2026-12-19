### Added

- Cluster redundancy policy store with SQLite backend for ordered home/bus priority lists, failover threshold, bus-independent failover, LLM stage pins, and named backup/NAS targets with secret references
- Owner-session-only API routes under `/api/cluster/redundancy/*` gated by `require_owner_session` (403 for agent tokens, registry tokens, device bearers, and unauthenticated requests)
- Tier detection (0-3) based on configured priorities and live sync targets
- Read-only cluster scan endpoint that never exposes IP addresses, tokens, secrets, or raw file listings, with `redact_for_cloud` option to replace hostnames and mount paths with opaque IDs

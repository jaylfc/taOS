### Added

- Single admission authority: broker reserves/releases in the per-GPU ledger, open A2A leases are admission holders, and resident engines and static app grants are counted as holders with measured MiB.
- POST /api/a2a/gpu/claim for bus-only nodes (not registered cluster workers) now returns a real lease_id instead of null; renew and release by lease_id work for bus-only nodes too.

### Fixed

- Broker VRAM ledger now subtracts A2A lease holdings, resident engine MiB, and static grant MiB when computing free VRAM, ensuring a single unified admission path.
- Bus-only node claims via POST /api/a2a/gpu/claim now return a non-null lease_id, and renew/release by that id function correctly without requiring a cluster worker registration.

### Added

- `GET /api/activity/devices`: the live figures of every machine in the cluster in one answer: processor, memory, disks, network, temperatures and each graphics card with its load, memory, temperature and power. Workers send them with their heartbeat; the Activity app gets a page for them next.

### Fixed

- The processor load in Activity no longer starts with a false 0, and Activity no longer holds up other requests while it measures.

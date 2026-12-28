### Fixed

- GPU: every VRAM reader now sees every NVIDIA card instead of only the first. One probe returns a row per GPU keyed by UUID, the VRAM ledger reserves per device and every reservation carries its device id, and the GPU arbiter admits on a second card when the first is full. One-card hosts behave as before.

### Added

- GPU placement records per app, engine or model (allowed GPU UUIDs or indexes or "any", and a RAM limit in MiB), with a read API that answers which cards a subject may use. No row means any card and no cap. No UI yet.

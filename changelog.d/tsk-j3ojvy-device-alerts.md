### Added

- **Paired devices can read cluster alerts**: `GET /api/device/v1/alerts` gives a device with the `activity:read` right the newest alerts that a cluster machine went offline or came back online (`worker.leave`, `worker.online`). At most 5, from the last 24 hours, and only alerts for everyone or for the device's own person. Alerts that person has read or archived, and kinds they muted, are left out.

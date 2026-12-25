# Cluster alerts for devices

<!-- Not numbered on purpose: the compiled docs/routes.md is at its size limit. Route module `tinyagentos/routes/device_alerts.py` -->

`GET /api/device/v1/alerts` (scope `activity:read`) gives a paired device
cluster alerts as `{"alerts": [{"id", "kind", "level", "title", "message",
"time"}]}`: only `worker.leave` and `worker.online`, newest first, at most 5,
none older than 24 hours. `title` is cut at 80 characters, `message` at 200,
`time` is ISO UTC. Only rows for everyone or for the device's own person are
shown; rows that person read or archived, and kinds they do not get live
(muted, style none, Do Not Disturb), are left out. No query parameters.
`401` without a valid device bearer, `403` without the scope.

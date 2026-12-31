# Activity for all cluster devices

`GET /api/activity/devices` (same rights as `/api/activity`) returns the live
figures of every device in the cluster:

```json
{"devices": [{"id": "local", "name": "controller", "role": "controller",
  "online": true, "updated_at": 1700000000.0, "age_seconds": 0.0,
  "hardware": {}, "stats": {"cpu": {}, "memory": {}, "npu": {},
  "gpus": [], "thermal": [], "disk": [], "network": []}}]}
```

Administrators see everything. Other people see the controller's figures and, for each worker, only its name and
whether it is online (`hardware: {}`, `stats: null`). A figure that cannot be read is `null`, never 0; so is a network rate until there is a second look to compare with.

The controller is listed first, then workers by name. Workers that are offline
keep their last figures with their age; a worker that never reported stats has
`stats: null`. `GET /api/cluster/workers` does not carry the figures. A phone or PC that only signs in is not a device here.

# Parity: native Cluster (devices)

Source of truth: the web app and routes at `origin/dev`. Web: `desktop/src/components/DeviceRights.tsx`
(`LABELS`, `WARNINGS`). Server: `tinyagentos/routes/devices.py` (`GET /api/devices`),
`tinyagentos/routes/device_rights.py` (`GET` and `PUT /api/devices/{id}/rights`).
Code: `native/apps/cluster/`.

Status: **first cut** (this app), **later** (not this card). The page is the signed-in owner's.
A device bearer, an agent or an admin acting for someone else is refused by the controller, and the
sentence is shown.

| Web | Route | Status | Notes |
|---|---|---|---|
| Paired devices: name, platform, last seen, blocked, signed out | `GET /api/devices` | first cut | Last seen is words. An empty display name shows the id. Unknown platforms are shown as sent. |
| One switch per right the controller lists | `GET /api/devices/{id}/rights` | first cut | Labels and the two explaining lines are the web `LABELS` and `WARNINGS`, word for word. A right with no label there is not shown. |
| Change one right | `PUT /api/devices/{id}/rights` body `{"right","enabled"}` | first cut | The switch shows the answer. Busy while saving. A failure puts the previous answer back and says why. A late answer for another device is dropped. |
| Refresh when the window is active, and after a save | n/a | first cut | Also F5 and Ctrl+R. |
| Narrow: list or one device, with a way back | n/a | first cut | The shared compact width. Escape or Back. |
| Signed out | session | first cut | The shared sign-in card. No form of this app's own. |
| Controller away, empty list, controller without the rights route | n/a | first cut | Each has its own state. A first failure is not shown as an empty list. |
| Remove, block, unblock, pairing, machines | `DELETE`, block routes, pairing | later | Out of this app. A blocked device stays in the list and its switches say they cannot be changed. |

# Parity: native Models

Source of truth: the web apps at `origin/dev` (`desktop/src/apps/ModelsApp.tsx`,
`desktop/src/apps/ProvidersApp.tsx`, `desktop/src/apps/SettingsApp/OfflineModelPanel.tsx`) and the
native Providers baseline (`5a52a493c`, `native/apps/PARITY-providers.md`).
Code: `native/apps/models/`, client `native/taos-client/src/models.rs` and `providers.rs`.

Models combines Models, Providers, and Offline model into one native app (`my.taos.models`,
`taos-models`) with three pages: **On your computers**, **Cloud services**, and **Offline model**.
Old links (`my.taos.providers` with `NoDisplay=true`, and `taos-providers --provider/--sheet`)
open Models on the Cloud services page; only one icon appears in the launcher.

Status: **included** (this app), **different** (on purpose, native way wins).

## Page 1: On your computers

| Web (`ModelsApp.tsx` / `ProvidersApp.tsx`) | Route | Status | Notes |
|---|---|---|---|
| Downloaded models on the controller and cluster workers | `GET /api/models`, `GET /api/cluster/workers`, `GET /api/cluster/this-computer` | included | Controller and workers shown by real machine name via `Taos::Machines`, never an IP address or a wrong "This computer" label. |
| Search models + source filter (All / Controller / Other computers) + per-computer chips | client-side over real data | included | Per-computer chips appear when more than one worker is connected. |
| Delete controller-local downloaded model | `DELETE /api/models/{modelId}` | included | Admin only; asks confirmation naming the model, its size, and the computer; inline error on failure; re-fetches catalogue on success. |
| Active downloads restored on open + progress polling + retry + dismiss | `GET /api/models/downloads`, `GET /api/models/downloads/{id}` | included | Restores running downloads immediately on open; polls every 1.5 s; rows stay in the order the downloads started; retry looks up the unfiltered catalogue and is offered only when the model of the download is known; failed rows can be dismissed. |
| Available models catalogue & download installer | `GET /api/models`, `POST /api/models/download` | included | Uses the same catalogue and installer as Store (no second download path). |
| No sample/mock data on error | `GET /api/models` | different | Never shows `MOCK_AVAILABLE`; keeps last real list or shows error + Try again. |
| Partial catalogue failure banner (main catalogue failed, worker models present) | `GET /api/models` + `GET /api/cluster/workers` | included | Keeps worker models visible with warning banner and Try again. |
| Add a computer | Cluster app (`taos-cluster --page machines --sheet add`) | different | Opens native Cluster straight on its add-computer sheet (`POST /api/cluster/pairing/manual`). If Cluster cannot be started, the page says so. |
| Local & network engines (status, lifecycle Start/Stop, Auto manage, Keep alive, Check now, Edit in place, Delete) | `/api/providers*` | included | Opens `ProviderPage`; shows "Not required" key text for local engines; lifecycle-aware Check messages for stopping/stopped/starting. |
| 30 s background refresh without losing selection | `/api/models`, `/api/providers` | included | Active when window is visible and focused. |

## Page 2: Cloud services

| Web (`ProvidersApp.tsx` / `ModelsApp.tsx`) | Route | Status | Notes |
|---|---|---|---|
| Cloud providers list + search | `GET /api/providers`, `GET /api/providers/types` | included | Kinds come from `/api/providers/types` with fixed list as fallback only. |
| State and answer time / Check now | `POST /api/providers/test` | different | "Answered" never claims the key works (the probe carries no key). |
| Switch on or off | `PATCH /api/providers/{name}` | included | Admin only; members see read-only. |
| API key (stored secret or inline settings key) | `POST`/`PUT /api/secrets`, `PATCH /api/providers/{name}` | different | Never shown; key save failure stops the add; failed add rolls back new key; existing secret name gets `-2`, never overwrites. Replacing a key other providers use gives this one its own unless asked to change it for them too. |
| Edit address | `PATCH /api/providers/{name}` | different | Always edited in place, never delete-and-add. |
| Delete provider | `DELETE /api/providers/{name}`, `DELETE /api/secrets/{name}` | different | Names agents using it (from `GET /api/agents`) and asks about deleting the key; never deletes a key still used by another provider. |
| Models list per provider (searchable) | from `GET /api/providers` | included | Searchable; first four then expand all. |
| Priority | `PATCH /api/providers/{name}`, then `GET /api/providers` | included | Shown and editable in place, 1 to 999 ("Order when several services can answer, lower goes first"). The controller takes it from #5186; an older one answers "updated" and ignores it, so the window reads the list again and says "This controller cannot change the order yet. Update it first." |
| Members read-only | `is_admin` | included | All write controls hidden/disabled for non-admins. |

## Page 3: Offline model

| Web (`OfflineModelPanel.tsx`) | Route | Status | Notes |
|---|---|---|---|
| Availability, model name, licence note, performance note | `GET /api/system/offline-model` | included | Shows unavailable state when `available` is false. |
| Licence acceptance gate | `POST /api/system/offline-model/accept-licence` | included | Blocks the enable switch until accepted by a human administrator. |
| Enable/disable toggle + background download/start polling | `PUT /api/system/offline-model` | included | Polls every 1.5 s while `starting` or `downloading`; determinate or indeterminate progress bar + size. |
| Running/Stopped status + plain error with expandable details | `GET /api/system/offline-model` | included | Members see read-only status. |

## Deep links & backwards compatibility

- `taos-models --page computers|cloud|offline`
- `taos-models --provider <name> --sheet add|key|address|priority|remove|form:<type>`
- `my.taos.providers` (`NoDisplay=true`) and `taos-providers ...` forward to `taos-models --page cloud ...`.

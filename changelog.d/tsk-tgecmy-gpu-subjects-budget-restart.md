### Added

- GPU settings API: `GET /api/gpu/subjects` lists every configured engine, every installed app that asks for a graphics card and every known model, placed or not, each with its placement, the device that hosts it, which limits its kind enforces and whether it can be restarted. `POST /api/gpu/subjects/engine/{id}/restart` reloads an engine where it runs through its engine-ctl, holding its card so the queue waits behind it; a hold this controller did not take is never overridden. `taosctl gpu subjects` and `taosctl gpu restart <engine>`.
- GPU placement: `vram_budget_mib` per app, engine or model; a queued job whose memory estimate is over a budget is refused with a plain reason (`taosctl gpu placement set --vram-budget-mib`). A PUT that leaves the budget out keeps it.

### Changed

- `PUT /api/gpu/placement/{kind}/{id}` refuses a field it does not know (422) instead of dropping it, and `true` is no longer read as 1 MiB.

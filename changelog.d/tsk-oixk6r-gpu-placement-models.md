### Added

- GPU placement for apps, engines and models: the queue now resolves placement model, then engine, then app, and a job may only use cards every layer allows; an image checkpoint name is its model id. A model's RAM cap is checked against what the job needs before anything is loaded, and cards too small for the job are ruled out. New API `GET /api/gpu/placement`, `GET|PUT|DELETE /api/gpu/placement/{kind}/{id}` (changes are admin only and wake waiting jobs) and CLI `taosctl gpu placement list|get|set|clear --kind app|engine|model`.

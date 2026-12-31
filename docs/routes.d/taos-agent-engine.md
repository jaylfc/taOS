<!-- taOS Agent engine setup routes -->
## taOS Agent engine

- `GET /api/taos-agent/engine` — returns the agent engine state (`idle|downloading|ready|failed`), reason (`network|room|damaged|access|broken|busy|unsupported`), and percent.
- `POST /api/taos-agent/engine/repair` — starts a repair/retry (admin only). Returns immediately; does not start a second download while one is running.

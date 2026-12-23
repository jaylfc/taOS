### Added
- Store: installed apps, available updates and install progress now follow changes made anywhere (another device, CLI, agent) via LiveQuery with `store.apps.changed` event kind. No reload or reopen needed.
- Settings: every page showing controller data uses LiveQuery with `settings.changed`, `providers.changed`, `cluster.workers.changed` or `models.changed` event kinds. Edited fields are never reset on refresh.
- Messages: the chat list follows `chat.channels.changed` and `agents.status.changed`; after reconnect the open chat fills the gap without duplicates.
- Activity: removed `m_workersTimer` 10s timer that only refetched `/api/cluster/workers`; workers are now kept fresh via LiveQuery with `cluster.workers.changed`.
- Shell: launcher, dock and search update when apps are installed, removed or updated via the Store LiveQuery, with no sign-out or shell restart.

### Fixed

- Controller shutdown now closes every aiosqlite-backed store's connection on lifespan exit (the backstop iterated `vars(app.state)`, which on Starlette's `State` object only yields `{"_state": {...}}` and closed nothing). Idle aiosqlite worker threads no longer keep the process alive past SIGTERM, so `systemctl stop` exits within the 5s graceful-shutdown bound instead of hanging until systemd's 45s `TimeoutStopSec` and SIGKILL.

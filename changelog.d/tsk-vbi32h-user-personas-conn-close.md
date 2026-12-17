### Fixed
- UserPersonaStore now closes every sqlite3 connection it opens (commit/rollback/close in `_connect`) and defers schema creation out of `__init__` into an explicit `init()` called from the app lifespan, with lazy init on first use so tests that never start the lifespan still work

### Fixed

- **Models: keep pre-migration install-tree models dir discoverable (#4605)** — after the models_root move, models placed under the install tree at <tree>/models (the old models_root() default) no longer surfaced in GET /api/models because models_dir and models_root both pointed at <data dir>/models only. The legacy install-tree location is now scanned as a read-only extra location when it exists and is non-empty: it is never created and never written to, so read-only release trees stay untouched, and the legacy data_dir/models scan target is kept.

# Config save and restore (`/api/config`, session-only)

<!-- Route module `tinyagentos/routes/settings.py`. Owner routes behind the session cookie plus the CSRF double-submit on writes; no registry scope reaches them -->

## API endpoints

### GET /api/config

- `{"yaml": "<serialised AppConfig>"}`

### PUT /api/config

- Body: `{"yaml": "..."}`
- Optional `?validate_only=true` to check without saving
- Answers `400` with `details` when validation fails

### POST /api/backup

- Downloads a tar.gz of the settings (secrets as `[REDACTED]`), installed apps, hardware and app catalogue

### POST /api/restore

- Multipart `file`, restores a backup tarball into the data dir
- `[REDACTED]` is filled from this machine only when the entry's name and address are unchanged; the rest is in `secrets_to_reenter`, `entries_to_check` and `message`
- **NOT `/api/settings/restore`**
- Over 64 MB: `413`. Over 256 MB unpacked, 64 MB per member or 10000 members, or an unsafe path: `400`, nothing written (`tinyagentos/safe_archive.py`)

## Important: both write paths REBUILD `AppConfig` field by field

- A field missing from either rebuild is dropped on the next save, and the user's setting is gone (#2375, #2374): add a new `AppConfig` field at BOTH sites in this module
- Never fix such a leak by removing the field from `to_dict()`: `save_config()` writes from there. `test_save_config_preserves_all_to_dict_keys` guards it

# Backup and restore (owner only)

<!-- Route module `tinyagentos/routes/settings.py`. Not in the compiled list: no registry scope reaches these routes -->

### POST /api/backup

- Downloads a tar.gz of `config.yaml` (secrets replaced with `[REDACTED]`), `installed.json`, `hardware.json` and the app catalogue
- Rules: `tinyagentos/secret_names.py` (key names) and `tinyagentos/secret_scrub.py` (inside text), shared with `GET /api/settings/export`

### POST /api/restore

- Multipart `file`, restores a backup tarball into the data dir
- A `[REDACTED]` value is filled from this machine only when the entry's name and address are unchanged; the rest is listed in `secrets_to_reenter` and `entries_to_check`, and `message` says it in words
- **The path is `/api/restore`, NOT `/api/settings/restore`**, even though the handler sits in `routes/settings.py` beside the `/api/settings/*` routes
- Upload capped at 64 MB, refused with `413` while the body is still arriving (`tinyagentos/middleware/upload_body_limit.py`, since FastAPI spools a multipart file before the handler runs); the tarball goes through `tinyagentos/safe_archive.py`, so over the shared bomb caps (256 MB declared uncompressed, 64 MB per member, 10000 members) or carrying a member the path-safe tar filter rejects, the restore answers `400` and writes nothing

# Storage areas (admin only)

<!-- Route module `tinyagentos/routes/storage.py`. Non-admin and agent tokens get `403`; host local token passes. `taosctl storage list|adopt|set-home|content` -->

## API endpoints

- `GET /api/storage/areas`: filesystems (`id` = fs UUID, or `serial:`/`dev:` without one; `model`, `size_bytes`, `free_bytes`, `fstype`, `encrypted`, `is_system`, `adopted`)
- `POST /api/storage/areas/{id}/adopt` `{name, content}`: record a mounted filesystem. `409` system, read-only, unmounted; `422` kind the fs cannot hold
- `PUT /api/storage/content/{kind}` `{area_id}`: home of `models|model-archive|backups|media`; live, no restart. `active: false` = recorded only (backups, media)
- `GET /api/storage/content`: `home`, `roots`, `available` for each kind that has a home

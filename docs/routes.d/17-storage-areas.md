# Storage areas (admin only)

<!-- Route module `tinyagentos/routes/storage.py`. Non-admin and agent tokens get `403`; host local token passes. `taosctl storage list|adopt|set-home|content` -->

## API endpoints

- `GET /api/storage/areas`: this machine's filesystems (id = fs UUID, model, size, free, fstype, `encrypted`, `is_system`, `adopted`)
- `POST /api/storage/areas/{id}/adopt` `{name, content}`: record a mounted filesystem. `409` system, read-only, unmounted; `422` kind the fs cannot hold
- `PUT /api/storage/content/{kind}` `{area_id}`: new data of `models|model-archive|backups|media` lands there; older roots stay readable; live, no restart
- `GET /api/storage/content`: each kind's `home`, `roots`, `available`

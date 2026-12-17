# Storage areas (admin only)

<!-- Agent path for drives and where models, archives, backups and media land. -->

An admin (or the host local token) can see drives and choose where NEW data goes. Agent tokens get 403.

- `taosctl storage list` (`GET /api/storage/areas`): drives with id (filesystem UUID), model, size, free, filesystem, `encrypted`, `is_system`, `adopted`.
- `taosctl storage adopt <id> --name <n> --content models,backups` (`POST /api/storage/areas/{id}/adopt`): records a drive that is ALREADY mounted. It never mounts, formats or unlocks. It refuses the system disk, read-only drives, and kinds the filesystem cannot hold (FAT32 cannot hold models; NTFS/exFAT cannot hold agent state). Kinds in this phase: `models`, `model-archive`, `backups`, `media`.
- `taosctl storage set-home <kind> <area_id>` (`PUT /api/storage/content/{kind}`): new downloads of that kind land on that drive under `<mount>/taos/<kind>`. Nothing moves; models already installed stay where they are and still resolve. The change is live, no restart. When `TAOS_MODELS_ROOT` (models) or `TAOS_ARCHIVE_ROOT` (model-archive) is set on the machine it overrides any stored home, so `set-home` answers 409 until it is unset.
- `taosctl storage content` (`GET /api/storage/content`): each kind's home, every root, and `available` (false when the drive is unplugged).

Engine containers: no code path bind-mounts the taOS models folder into a container today (docker engines use their own named `models` volume; LXC engines get only GPU devices), so only the controller and host-installed engines see these roots. Host engines keep the model paths they were installed with; mlx (macOS) and hf_multi resume checks look only in the home root.

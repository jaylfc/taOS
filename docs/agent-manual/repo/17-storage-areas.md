# Storage areas (admin only)

<!-- Agent path for drives and where models and the model archive live. -->

An admin (or the host local token) can see drives and choose where NEW data goes. Agent tokens get 403.

- `taosctl storage list` (`GET /api/storage/areas`): drives with `id` (filesystem UUID; `serial:`/`dev:` when there is none), `model`, `size_bytes`, `free_bytes`, `fstype`, `encrypted`, `is_system`, `adopted`, `not_active_yet`.
- `taosctl storage adopt <id> --name <n> --content models,backups` (`POST /api/storage/areas/{id}/adopt`): records a drive that is ALREADY mounted. It never mounts, formats or unlocks. It refuses the system disk, read-only drives, and kinds the filesystem cannot hold (FAT32 cannot hold models; NTFS/exFAT cannot hold agent state). Kinds in this phase: `models`, `model-archive`, `backups`, `media`.
- `taosctl storage set-home <kind> <area_id>` (`PUT /api/storage/content/{kind}`): the home of that kind becomes `<mount>/taos/<kind>`. Nothing moves. The change is live, no restart. When `TAOS_MODELS_ROOT` (models) or `TAOS_ARCHIVE_ROOT` (model-archive) is set on the machine it overrides any stored home, so `set-home` answers 409 until it is unset.
- `taosctl storage content` (`GET /api/storage/content`): each kind that has a home: `home`, every root, `available` (true only when that same drive is mounted there) and `active`.

## What is active

- `models`: new downloads and LoRA adapters land in the home. Models installed before the move stay where they are, still list and are still reused.
- `model-archive`: the archive is read (listing and promotion on worker join) from the home and every earlier archive folder. No part of taOS puts files into the archive by itself. Automatic promotion COPIES an archived model into the home and KEEPS the archive copy; removing the archive copy happens only when a person asks. A model already in the home is not copied again, and a copy that does not fit is refused with a plain reason before it starts.
- `backups`, `media`: **not active yet**. The home is recorded and nothing else: data snapshots and media still go where they went before. Do not tell a person their backups are on that drive.

## A drive that is not connected

taOS checks the drive before every write or move. If it is missing, or a different drive is mounted at its path, the action is refused with `drive <name> is not connected` and nothing is changed: model and LoRA downloads, installs, uninstalls, LoRA delete, and promotion of archived models (the refusal is in a `model.promotion_refused` notification and in the `refused` field of `POST /api/cluster/promote-archived`; the model stays archived). `POST /api/store/uninstall` of a model answers 409 and leaves it installed. Reads keep working, including models on other drives. Fix: connect and mount the drive, then retry.

Uninstalling a model is refused while ANY drive that ever was a models home is missing, because copies may be on it. There is no command yet to forget a drive that is gone for good.

Not covered: a drive pulled in the middle of a write, and `scripts/install-rknpu.sh` and `scripts/migrate-model-layout.sh`, which do not read stored homes. mlx installs and uninstalls, and multi-file resume checks, look only in the home.

Engine containers: no code path bind-mounts the taOS models folder into a container today (docker engines use their own named `models` volume; LXC engines get only GPU devices), so only the controller and host-installed engines see these roots. Host engines keep the model paths they were installed with.

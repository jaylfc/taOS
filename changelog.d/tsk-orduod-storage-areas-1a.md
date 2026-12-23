### Added

- Storage areas, first phase (admin only). See the drives on this machine with
  `taosctl storage list` (`GET /api/storage/areas`), adopt one that is already
  mounted with `taosctl storage adopt <id> --name <n> --content models`, choose
  it as a home with `taosctl storage set-home models <id>`, and check it with
  `taosctl storage content`. taOS never mounts, formats or unlocks a drive, and
  refuses the system disk, read-only drives and filesystems that cannot hold the
  chosen content. Why: models outgrow the system disk.
- Models home: new downloads and LoRA adapters land on the chosen drive with no
  restart. Models installed earlier are not moved and still list and load.
- Model archive home: archived models are listed and promoted from the home and
  every earlier archive folder.
- A drive that is not connected: taOS refuses to write to or move onto its empty
  mount point ("drive X is not connected"). Installs, uninstalls, LoRA ingest
  and delete, and promotion of archived models change nothing; archived models
  stay archived and reading keeps working. Connect the drive and retry.
- Upgrade: nothing to do. With no home chosen, everything is where it was.
  A new `storage_areas.db` is created in the data folder.
- Known limits: the backups and media homes are recorded but not active yet (no
  backup or media file goes there); a drive pulled during a write is not
  covered; a drive that is gone for good cannot yet be forgotten, so model
  uninstall stays refused if it was ever a models home.
- Web and mobile: no screen for storage yet, only the API and `taosctl`.

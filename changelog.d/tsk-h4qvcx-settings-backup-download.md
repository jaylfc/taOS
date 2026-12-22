### Fixed
- Settings > Back up settings now actually downloads the backup file (earlier versions showed "Backup created successfully." but saved nothing). The button text and heading were renamed from "Create Backup" / "Backup & Restore" to "Back up settings" with honest copy explaining what is and isn't included.
- Backup archive includes config.yaml, installed.json, hardware.json, and the app catalog. Saved secrets (the secrets store) are left out, but config.yaml can contain private keys — keep the download safe.
- Files inside agent containers live in the container storage pool, outside the data folder, so they are not included in any backup created through Settings or by copying the data directory.
- Scheduled backup is configured in Settings > Back up settings > set frequency (not "Schedule"), and writes to data/data-backups on the same drive.

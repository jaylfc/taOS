### Fixed
- Settings > Back up settings now actually downloads the backup file (earlier versions showed "Backup created successfully." but saved nothing). The button text and heading were renamed from "Create Backup" / "Backup & Restore" to "Back up settings" with honest copy explaining what is and isn't included.
- The download status colour now follows an explicit success flag instead of scanning the message text, so a failed download (including an empty response) can no longer be shown in the success colour.
- The backup tests now assert the anchor's download attribute and that click() ran, for both the backup and the export buttons, so a rename or a missing click fails the suite instead of passing silently.

### Changed
- Backup wording now matches the code: the archive holds config.yaml, installed.json, hardware.json and the app catalog; the saved Secrets store is not in it, but config.yaml goes in raw and can contain provider API keys and other private keys. The full-backup instructions say the data directory copy does not include agent containers (Incus keeps them in its own storage pool) and use cp -a so owners and modes survive.
- The automatic backup schedule is documented where it can actually be set: taosctl settings set-backup-schedule daily (or weekly, off) or the /api/settings/backup-schedule route. The Settings page has no schedule control.
- SettingsApp.tsx split: BackupSection and the downloadBlob helper moved to desktop/src/apps/SettingsApp/BackupPanel.tsx, keeping the file within its size baseline.

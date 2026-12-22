### Fixed
- Settings backup download: moved BackupSection and downloadBlob helper to desktop/src/apps/SettingsApp/BackupPanel.tsx to respect file size limit (SettingsApp.tsx reduced from 1295 to 1105 lines, now under the 1261 limit).
- BackupPanel: status colors use explicit ok/failed state instead of text matching, fixing green "Empty response" bug.
- Backup texts corrected: archive includes config.yaml, installed.json, hardware.json, app catalog; saved secrets (secrets store) excluded but config.yaml may hold private keys — keep download safe; container files live outside data folder and are not included in any backup.
- Scheduled backup configuration path corrected to Settings > Back up settings > set frequency (was "Schedule").
- docs/taos-agent-manual.md size reduced to 18498 chars (under 18500 limit) by shortening backup answer and other answers in docs/agent-manual/08-answer-templates.md.
- Stricter backup tests: verify anchor href/download/click, exact filename via fixed clock, empty blob failure state.

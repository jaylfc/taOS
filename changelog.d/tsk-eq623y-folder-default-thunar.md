### Fixed
- Default folder handler (`inode/directory`) in `taos-desktop-session` (0.2.3) is now set to `thunar.desktop` via `/usr/share/applications/taos-mimeapps.list`, with `thunar` added to `Depends`, so folders open in Thunar instead of Kate under `XDG_CURRENT_DESKTOP=taOS` while preserving user overrides in `~/.config/mimeapps.list`.

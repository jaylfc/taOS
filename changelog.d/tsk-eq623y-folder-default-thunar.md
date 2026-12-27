# Default folder handler set to Thunar in taos-desktop-session

`taos-desktop-session` (0.2.3) now depends on `thunar` and ships `/usr/share/applications/taos-mimeapps.list` with `inode/directory=thunar.desktop`. Under `XDG_CURRENT_DESKTOP=taOS`, `xdg-open`, GTK portals, and apps opening folders now launch Thunar instead of falling back to Kate, while preserving any user override in `~/.config/mimeapps.list`.

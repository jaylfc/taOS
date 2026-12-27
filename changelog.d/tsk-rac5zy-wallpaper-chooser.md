---
category: Added
---
Native wallpaper chooser and live per-monitor wallpaper switching:
- `taos-theme wallpapers [--json]` and `taos-theme set-wallpaper <id>|theme`, per-theme `"wallpaper"` picks in `appearance.json`, and `skin.wallpaperId` in `theme.json`.
- `taos-kwin-wallpaper` now sizes a fitting picture per enabled monitor (accounting for 90/270 degree rotation), reloads live via inotify without polling (starting the new `swaybg` before stopping the old one), and maintains `$XDG_STATE_HOME/taos/current-wallpaper` for both desktop and mobile lock screens.
- Settings > Appearance adds the Wallpaper chooser (`appearance.wallpaper`) with `"Follow theme"`, keyboard navigation, radio roles, and 2-per-row phone layout; desktop right-click "Change wallpaper" deep-links straight to `appearance.wallpaper`.

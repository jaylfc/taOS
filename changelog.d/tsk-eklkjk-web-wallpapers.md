### Added
- Web desktop wallpapers (tsk-eklkjk): Fjord, Dune, Flow, Mesh and Terrain ship
  as wallpaper choices and as builtin themes (Fjord, Fjord Light, Dune, Dune
  Light). Each wallpaper carries per-size picture files (dark + light, six
  screen shapes from 1080x2400 portrait to 5120x1440 ultrawide) plus a small
  thumb for the picker tiles. A pure `pickWallpaperFile(files, width, height)`
  picks the picture that fits the viewport the same way the native desktop's
  `taos-wallpaper path` does (same orientation first, nearest aspect, smallest
  large-enough, else largest); the desktop, phone and settings surfaces re-pick
  on resize. Every existing wallpaper and the Graphite default are unchanged.

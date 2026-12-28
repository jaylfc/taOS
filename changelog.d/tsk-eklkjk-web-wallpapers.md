### Added
- Web desktop wallpapers (tsk-eklkjk): Fjord, Dune, Flow, Mesh and Terrain ship
  as wallpaper choices and as builtin themes (Fjord, Fjord Light, Dune, Dune
  Light). Each wallpaper carries per-size picture files (dark + light, six
  screen shapes from 1080x2400 portrait to 5120x1440 ultrawide) plus a small
  thumb for the picker tiles. A pure `pickWallpaperFile(files, width, height)`
  picks the picture that fits the viewport the same way the native desktop's
  `taos-wallpaper path` does: same orientation first, then the nearest aspect
  ratio (compared on a log scale so wider and narrower count the same), then
  within that ratio the smallest picture that is large enough, else the largest
  of that ratio. The desktop, phone and settings surfaces re-pick on resize
  (debounced), preload the new picture before swapping it in so there is no
  flash, and drop back to no picture in the same render when the active
  wallpaper has no per-size files. A picture picked from Wallhaven replaces one of
  these wallpapers on every surface, and stays there: the wallpaper from before no
  longer comes back a moment later. Every existing wallpaper and the Graphite
  default are unchanged.

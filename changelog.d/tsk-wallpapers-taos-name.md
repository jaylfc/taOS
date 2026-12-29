### Added

- **Every wallpaper now comes with and without the taOS name.** Neural, Flow, Mesh, Terrain, Fjord and Dune show the name in the middle in a new rounded lettering: straight, in the colours of the picture, with a soft reflection below it as if it stood at the water. In Settings, Appearance, the new choice "taOS name on the wallpaper" switches between With and Without for the picture you have, in dark and in light, and keeps your choice when you pick another picture. The lock screen and the sign-in screen show the same picture without the name, so it is never behind the clock, the person or the password. `taos-wallpaper list` and `taos-theme set-wallpaper` know the versions without the name as `neural-plain`, `flow-plain` and so on (taos-wallpapers 0.3.0).

### Changed

- **Fjord and Dune had no name on them until now.** If you use one of them, it shows the name after this update. Choose "Without" in Settings, Appearance to have it as before.

### Fixed

- **The lock screen keeps the last good wallpaper when a new one fails.** If a new picture failed a moment after it was chosen, the desktop went back to the old one, but the lock screen kept pointing at the broken picture.

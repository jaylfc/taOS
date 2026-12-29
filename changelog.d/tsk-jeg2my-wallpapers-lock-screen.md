### Added

- Settings, Appearance (web desktop and phone view): the six taOS looks (Neural,
  Flow, Mesh, Terrain, Fjord, Dune) in dark and light, with a "taOS name" switch
  (With / Without).
- Settings, Appearance: "Lock screen picture". "Same as the desktop" is the
  standard; "Own picture" keeps a separate one. The choice is stored with the
  desktop settings, so it follows you to your other devices. Agents and scripts
  set it with `PUT /api/desktop/settings` (`lockOwn`, `lockWallpaper`).

### Changed

- The device's own lock screen now shows your desktop wallpaper, taOS name
  included, instead of a plain dark background. It is veiled behind the clock and
  the password field so both stay readable (dark text on light pictures), and on
  this screen the password, "Sign in" and "Stay signed in" sit in one low row.
- Fjord and Dune are now listed as "without the name", and the first Flow, Mesh
  and Terrain pictures as "(earlier)". Your present wallpaper does not change and
  nothing was removed.

### Known limitations

- The sign-in card seen from other computers has no picture.
- Animated wallpapers and pictures from the web are not drawn on the lock screen.

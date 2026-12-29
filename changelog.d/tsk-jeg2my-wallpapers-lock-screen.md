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
- Choosing the Dune, Dune Light, Fjord or Fjord Light theme now brings its
  picture with the taOS name. A wallpaper you picked yourself stays. If one of
  these themes is already on, your picture does not change until you choose the
  theme again or pick "taOS name: With".
- On the lock screen, when the picture carries the name, the agent list ends
  above it and scrolls inside itself; the clock and weather sit a little tighter
  on phones and short screens to make room.
- Fjord and Dune are now listed as "without the name", and the first Flow, Mesh
  and Terrain pictures as "(earlier)". Your present wallpaper does not change and
  nothing was removed.

### Fixed

- The on-screen keyboard on phones was cut off at both sides (no q, a, p or l).
  All keys now fit screens from 360 px wide.
- The lock screen kept the light picture when the desktop had since gone dark
  (follow the day, or another device).

### Known limitations

- The PIN keypad covers part of the name while it is open.
- On screens much wider than 16:9 the Graphite and Classic pictures are cropped,
  so the agent list can reach into their name.

- The sign-in card seen from other computers has no picture.
- Animated wallpapers and pictures from the web are not drawn on the lock screen.

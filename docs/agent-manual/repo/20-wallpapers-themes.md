# Wallpapers and themes (web desktop)

<!-- How the web desktop's wallpaper and theme choices work. NOT compiled into
the agent manual (it is at its size limit); read it in the repo, the way
repo/19-screensaver-scene.md is. -->

The web desktop ships picture wallpapers and builtin themes for the new look. When
someone asks what wallpapers or themes exist, or why a wallpaper looks a certain way
on their screen, these rules hold.

## Wallpapers

- Six taOS looks: Neural, Flow, Mesh, Terrain, Fjord and Dune, each in dark and
  light, with and without the taOS name. Ids: `<look>-taos` (with) and
  `<look>-plain` (without); Fjord and Dune without the name are `fjord` and
  `dune`. The first pictures of Flow, Mesh and Terrain stay available as `flow`,
  `mesh` and `terrain`, shown as "(earlier)".
- The pictures live in `static/wallpapers/<id>/`. The new ones come in one size
  per screen class (1080x2400, 2560x1440, 3440x1440, 3840x1200); the earlier ones
  in six. A device downloads only the file it shows, plus the 480 px tiles when
  Settings is open (`thumb.jpg`, `thumb-light.jpg`).
- The older built-in gradients, including the Graphite default, are unchanged and
  stay available. Graphite is still the default wallpaper.
- A wallpaper is not one picture stretched to every screen. The desktop picks the
  file that fits the viewport the way the native desktop's `taos-wallpaper path`
  does: the same orientation first, then the nearest aspect ratio (compared on a
  log scale so wider and narrower count the same), then within that ratio the
  smallest picture that is large enough, else the largest of that ratio. The
  picker is re-run when the window changes size (debounced 250 ms), and a picture
  is only swapped when the answer changes, with the new one loaded before the old
  one goes, so there is no flash. Do not describe the wallpaper as a single fixed
  image.
- The tiles and the Dark / Light / Follow the day pictures in Settings load the small
  picture of their scheme (`wallpaperPreview` in `builtin-wallpapers.ts`), never the
  4K one. A new picture wallpaper needs both small files.
- Changing between two colour sets keeps the wallpaper. Coming back to a colour set
  from another theme (for example Indigo) brings back the wallpaper of that set.
- A wallpaper chosen from Wallhaven, and a wallpaper remembered per theme
  (`wallpaperIdByTheme`), keep working as before.

## Choosing, and the lock screen

Settings, Appearance, on the desktop and on a phone: the six looks, a "taOS name"
switch (With / Without), and "Lock screen picture": "Same as the desktop" (the
standard) or "Own picture". Light or dark follows the theme.

An agent does the same with an administrator session:
`PUT /api/desktop/settings` with any of `wallpaper` (an id above),
`wallpaperScheme` (`dark` or `light`; the web desktop sends it at start and on
a theme change, when the controller holds the other one), `lockOwn` (true or false) and `lockWallpaper` (an id).
A save changes only the fields it names, also when another save runs at the
same moment. `GET /api/desktop/settings` reads them back. A running desktop takes a change the
next time it loads.

- The lock screen here is the device's own screen (`/auth/login` on the console of
  a single-account install). The sign-in card other computers see has no picture.
- "Same as the desktop" is the very same picture, name included. Behind the clock
  and the password field (the top 31% and from 78% down) it carries a veil so text
  stays readable: black under white text on a dark picture, white under dark text
  on a light one. The band where the name stands is left alone.
- When the shown picture carries the name (`*-taos`, Graphite, Classic and the
  earlier Flow, Mesh and Terrain), the agent list ends above it and scrolls inside
  itself (`tinyagentos/lock_list.py`; on very small or very wide screens there is
  no room for a card above the name). The other lock screen tabs are not cut. The PIN keypad covers part of
  the name while it is open.
- The settings are the controller's one set, whoever saves them. With a second
  account there is no lock screen at all.
- An own picture that is no longer there falls back to the desktop's.
- Animated wallpapers and pictures from the web cannot be drawn on the lock
  screen; it keeps its plain background.

## Themes

Settings, Appearance holds them (the section was called Themes).

### Colour sets

- Four sets, the same as the native desktop's, each dark and light: Graphite
  (mint), Ice, Warm and Mono. The theme ids are `<set>-<scheme>`: the set is
  `graphite`, `graphite-ice`, `graphite-warm` or `graphite-mono`; the scheme is
  `dark`, `light` or `auto` (Follow the day: it switches with the device's light
  or dark setting while the page is open).
- A person picks Dark, Light or Follow the day, then a colour circle. An agent
  does the same with `PUT /api/preferences/themes` and
  `{"active_theme_id": "graphite-warm-auto"}` (an administrator session; the
  desktop takes it the next time it loads). `GET /api/themes` lists installed
  themes only, not the built-in ones.
- A person who never chose a theme gets Graphite dark. A stored choice,
  `default` (taOS Dark) included, is kept. A colour set never changes the
  wallpaper.
- The values are byte copies of the native `theme.json` files in
  `desktop/src/theme/colour-sets/data/`; `convert.ts` beside them is the only
  place that maps them to web tokens. Never edit a value by hand: copy the
  native file again and update the checksum in the data test.

### The older themes (More themes)

- Four builtin themes ship for the new look: Fjord, Fjord Light, Dune and Dune
  Light. Each carries the tokens of taOS Dark or taOS Light with only the accent
  tokens changed, and sets its own wallpaper, the one with the taOS name, as the
  theme default. A wallpaper the person picked is kept.
- Dark then light accent: Fjord `#4fd8b4` and `#0d7f68`; Dune `#ff9d66` and
  `#b8501c`. Where the accent is text or carries text it reads at 4.5:1 contrast or
  better on the theme's body colour.
- Dark or light follows the selected taOS theme, not the system scheme: Fjord Light
  stays light, and shows the light pictures, when the system is dark. The one
  exception is a colour set chosen as Follow the day.

## Where this lives

- `desktop/src/stores/builtin-wallpapers.ts`: the `Wallpaper` type (with its
  per-size `files`), the picture wallpapers, and `wallpaperFiles`.
- `desktop/src/stores/taos-looks.ts`: the six looks and their ids.
- `tinyagentos/lock_picture.py`: the lock screen's picture.
- `desktop/src/stores/theme-store.ts`: the wallpaper list state, the per-theme
  wallpaper memory, and the theme store.
- `desktop/src/stores/pick-wallpaper-file.ts`: the pure `pickWallpaperFile` picker.
- `desktop/src/hooks/use-picked-wallpaper.ts`: the resize-debounced, no-flash hook
  the desktop, phone and settings surfaces use.
- `desktop/src/theme/builtin-themes.ts`: the older builtin themes.
- `desktop/src/theme/colour-sets/`: the four colour sets.
- `desktop/src/stores/theme-choice.ts`: choosing, previewing and restoring a theme.
- `desktop/src/apps/SettingsApp/AppearanceChoice.tsx`: the Appearance page's choice.
- `desktop/src/components/WallpaperPicker.tsx`: the picker, with its thumb tiles.

A contributor changing the wallpaper or theme work should read
`docs/design/desktop-shell.md` (the Wallpaper and Theme Engine sections).

### Added

- **Colour sets on the web desktop** (`tsk-4hepd3`): the native desktop's four colour sets, Graphite, Ice, Warm and Mono, each dark and light, so the web apps can match the native ones.
  - Where: Settings > Appearance (the section was called Themes). Pick Dark, Light or Follow the day, then one of the four circles under Colours. It applies at once.
  - Follow the day switches with the device's light or dark setting while the page is open.
  - Keyboard: each of the two rows is one tab stop; arrow keys, Home and End move and choose.
  - Agents: `PUT /api/preferences/themes` with `{"active_theme_id": "<set>-<dark|light|auto>"}`, where the set is `graphite`, `graphite-ice`, `graphite-warm` or `graphite-mono`. It applies the next time the desktop loads.
  - Choosing a colour set never changes the wallpaper.
  - Theme packages and agent-made themes may now also set `--color-on-accent`, `--color-switch-off`, `--color-warning-text`, `--color-mention`, `--color-shell-danger`, `--color-shell-ok` and `--color-scrollbar`.

### Changed

- **If you never chose a theme, the desktop is now Graphite dark** (graphite grey with a mint green accent). A theme you chose, taOS Dark included, stays exactly as it was. The older themes are all still there under More themes. To go back, choose taOS Dark there and press Keep.
  - The saved theme is one setting for the whole installation and only an administrator can change it (unchanged). Settings now says when a choice was not saved.

### Fixed

- Revert after previewing a theme now returns to the theme in use instead of always to taOS Dark.
- Known limitation: screens that paint their own fixed colours (for example blue highlights in Settings) look the same in every set.
- Known limitation: the scrollbar takes the native colour, which is faint (under 3:1 against its ground).

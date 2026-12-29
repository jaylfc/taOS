### Added

- **Dock size and magnification are two sliders**, as on a Mac, in the dock's own settings panel and in Settings, under
  Dock. Size runs from 20 to 64 pixels, so the dock can now be smaller than the old Small (28). Magnification runs from
  Off to Large. The dock follows while you drag and saves once, when you let go. This is so the dock can be set to
  suit the person and the screen, not only one of three sizes.
- Drag the empty space between two sections of the dock up or down (sideways on a left or right dock) to resize it.
- From a terminal or an agent: `taos-dock set size 24`, `taos-dock set magnify 30`, and
  `taos-dock preview size 40` / `preview end` to try a value without saving it.

### Changed

- Everything in the dock now grows and shrinks with its size: islands, gaps, badges and island text (never under
  10 px). At Medium and Large this makes the islands, their text and the gaps between them larger than before; the
  icons and the dock's thickness are as they were, and Small looks as before apart from the location letter on an icon,
  now 10 px.
- With the dock on several screens it is sized to fit the smallest of them.

### Upgrade

- Nothing to do. An existing `dock.json` with `small`, `medium`, `large`, `true` or `false` keeps its size and is not
  rewritten. To roll back, note that an older dock reads a numbered size as Small and a numbered magnification as off.
- `taos-dock set magnify 1` now means level 1; use `true` or `on` to switch magnification on.

### Known limitations

- A magnified icon overlaps its neighbours at high levels; they do not move aside.
- At large sizes on a narrow screen the measuring islands fold away to make room.
- The square-cell theme style and the opened island card keep their own size.

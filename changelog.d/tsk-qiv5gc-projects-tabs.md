### Added

- Projects (native app): a tab row under the project's name on a desktop, with a More menu for tabs that do not fit,
  and a sideways-scrolling pill row on a phone. Only finished tabs show, so today it holds Board alone; the other
  tabs arrive one at a time.
- Keys: Ctrl+PageUp and Ctrl+PageDown move between tabs, Ctrl+1 to Ctrl+9 pick one, Left and Right move along the row.
- Launch flags for people and agents: `taos-projects --tab <id>` opens a tab and `--file <path>` opens Files.
  `--card` and `--view` open the Board. An unknown or unfinished tab opens the default tab and logs one line.
- The tab chosen last is remembered for each project.
- Screen readers and agents see a tab list with named tabs and which one is selected.
- For contributors: each tab has its own folder, fake and test target under `native/apps/projects/`, described in
  "Projects tabs" in `native/README.md`.

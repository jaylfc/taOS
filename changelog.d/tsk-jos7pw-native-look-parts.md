### Added

- Native apps: the shared parts of the new look, so that apps stop drawing their own: a full colour avatar, a person or agent row, a group header, a round icon button, a round search field, a side column, a question card and larger pill buttons (36 px, 44 on a phone). Every one works from the keyboard with a visible focus ring, reaches 44 px on a phone and takes its colours from the theme. The question card shows no tick when the question needs more than 4 lines: it offers Open instead, so nobody approves words they cannot read. No app uses these parts yet; each app changes when it is redesigned. Developers find them in `Taos.Apps` (see `native/README.md`, "The parts of the new look").

### Changed

- Native Decisions and Notifications keep a reading width of 720 px in the middle of a wide window instead of stretching tabs, cards, filters and buttons across it. Phone and narrow windows look as before.
- Native buttons that cannot be pressed are now a flat neutral colour with dim text instead of a faded accent colour. This includes Store and Survival.

### Fixed

- Native Settings, Setup, Activity and the Agents details no longer put extra space around hyphens ("Wi-Fi", "sign-in"). Numbers in Activity's process list keep figures of one width.

- No upgrade steps. To go back, install the previous native build.

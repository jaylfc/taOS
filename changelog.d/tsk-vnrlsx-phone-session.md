### Added

- Phone session on KWin (`taos-kwin-session --profile mobile`): starts locked, one app at a time, the launcher as the home screen under the apps (`taos-launcher daemon --home`), the taOS button as the home button (`taos-window home`), and a session that ends itself, so the previous shell comes back, when the screen guard stops, the panel does not go off or KWin hangs.

### Fixed

- On a sway session the bar no longer sets a screen of unknown size to 100% scale: it keeps the scale the compositor chose, or the one saved for that screen. (On KWin the bar never sets the scale.)

### Added

- Phone session on KWin (`taos-kwin-session --profile mobile`): starts locked, one app at a time, the launcher as the home screen under the apps (`taos-launcher daemon --home`), the taOS button as the home button (`taos-window home`), and a screen guard that must be running.

### Fixed

- The bar no longer sets a screen of unknown size to 100% scale: it keeps the scale the compositor chose. A phone panel reports no size, so everything on it was drawn tiny.

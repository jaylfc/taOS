### Fixed
- In the first two minutes after signing in, a link in an app from Flathub did nothing and some apps came up late. The desktop service behind them (the portal) had been asked for before there was a display, was stopped, and was not asked for again. The session starts it, with its two helpers, as soon as the display is there.

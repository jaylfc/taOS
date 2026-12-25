### Added

- Lock and screen settings (native Settings app): a "Start screensaver after" row (1 minute to 1 hour, or Never) writes `saver_start` in `~/.config/taos/power.json`, with a note showing the real lock time when the running power service counts it. "Turn display off after" adds 3-hour and 6-hour choices, and "Require password" adds 30-minute and 1-hour choices.

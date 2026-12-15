### Added
- Native desktop: real display sleep, lock and sleep settings. Settings has a new "Lock and screen" page (turn the display off after 1 minute to 1 hour or never, require a password immediately or after a delay, sleep the computer, lock now, keep the display on while media plays, dim before turning off; battery and power adapter times appear only on a computer with a battery). The new `taos-power` service reads the same file (`~/.config/taos/power.json`), picks up changes at once, and holds off while a video plays (it answers `org.freedesktop.ScreenSaver` and the other inhibit interfaces). `taos-power get|set|plan|status|lock` does the same from a script or an agent.

### Changed
- Native desktop: `taos-kwin-session` stops the hand-placed `taos-display-sleep-stopgap` service at session start instead of restarting it; `taos-power` replaces it.

- Review fixes: the taos-power daemon now removes the compositor socket watch when the connection is lost, and the tests pin that a bad value keeps the settings file, that sleep defaults to never, and that an unparseable file is moved aside.

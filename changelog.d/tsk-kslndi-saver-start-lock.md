### Added

- Native desktop: the screen timer (`taos-power`) can now start, watch and end a screensaver picture: before the lock, and again over the lock screen. Before the lock, moving the pointer keeps the picture up (it is to show its close button then) and a key, a click, a touch or that button closes it; the password time then counts from your last movement. Over the lock screen any key or movement ends it, and left alone for a minute it comes back. It never delays or replaces the lock. The picture program itself is not included yet, so nothing new appears on screen; `taos-power status` says "no picture program installed".

### Changed

- Native desktop: with a screensaver on (`taos-power set saver_start 10`), the standard is now: password 5 minutes after the screensaver starts, and the display never turns off. A password delay or display time you chose yourself stays. Without a screensaver nothing changes. An agent reads and sets the same values with `taos-power get` and `taos-power set`.
- Native desktop: the computer now asks for the password after waking from any sleep, also sleep started from the menu or by closing the lid, unless "require password" is Never. taOS keeps `LockOnResume` in `~/.config/kscreenlockerrc` in step with that setting.

### Fixed

- Native desktop: once the screensaver start time has passed, the lock comes at its time whatever happens in between: a video or call that asks the screen to stay on, mains or battery, a restart of the screen timer, a reconnect, or sleep. Using the computer (or a program that reports you as active) moves it; with the screensaver up it then comes the password time after your last movement. A later setting counts after your next input; an earlier one counts at once.
- Native desktop: a lock that was asked for is checked. If the screen is not locked, it is asked for again every 5 seconds, and `taos-power status` says so.

### Upgrade notes

- Sign out and in once after the update so that the new screen timer runs.
- Known limitations: no screensaver picture is included in this change. While a program holds a window-level keep-awake, the desktop cannot see your input, so the screen can lock while you are using it.

### Changed
- Native desktop: the password no longer depends on the display turning off. The screen now locks at the earlier of the screensaver start and the display turning off, plus your "Require password" delay, so it still locks when the display is set never to turn off. When the screen timer itself puts the computer to sleep, it locks first unless the password is set to never.
- New setting `saver_start` (minutes without input before the screensaver starts, `never` for none), read and set with `taos-power get saver_start` and `taos-power set saver_start 10`. `taos-power status` has a new "idle picture" line. While it is on, the password delay is 15 minutes and the display turns off after 3 hours, unless you had chosen those yourself; your own choices stay.
- Settings > Lock and screen shows the values in force and explains what the password delay counts from.

- Upgrade notes: the screen timer that is already running keeps the old rule until you next sign in. Until then `taos-power status`, `taos-power plan` and Settings do not promise a lock from the screensaver, keep the "never locks by itself" warning where it applies, and ask you to sign out and in once. They make no such promise either while the screen timer is not connected to the display system, and say so. Nothing else to do. The screensaver is off until chosen, and settings without `saver_start` keep exactly the same lock, display and sleep times. To undo, run `taos-power set saver_start never`.
- Known limitations: no screensaver picture is drawn yet and Settings has no row to switch one on; both are planned. Because nothing draws yet, turning `saver_start` on with no password delay of your own makes the lock come later than before (15 minutes after the start).

### Fixed
- Native desktop: after a settings change the screen timers now always follow the settings in force. A display that had turned off or dimmed comes back on when a change alters its timers.
- Two programs changing lock settings at the same moment (Settings and `taos-power set`, for example) could lose one of the choices. They now take turns, and Settings reads the file again before it changes its one value. If it cannot get its turn within about a second, it says the setting was not saved.
- When a damaged settings file is replaced, the password is now asked at once, whichever setting you were changing.
- On Lock and screen, a change that cannot be saved no longer stays shown: the control goes back to the value in force, beside the message.

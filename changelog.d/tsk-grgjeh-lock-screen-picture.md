### Added

- **Choose the lock screen picture.** Settings, Appearance, Lock screen offers two choices. "Same as the desktop" is the standard: the lock screen shows your desktop picture, with or without the taOS name as on the desktop, and follows it when you change it. "Own picture" keeps a picture of its own: pick one of the installed pictures, with or without the taOS name. It does not change when you change the desktop picture, the theme or the mode. Switching back to "Same as the desktop" takes the desktop picture at once. It works on the desktop and the phone lock screen, is kept per person, and is reached by keyboard (Left and Right between the two choices, Return on a picture).
- **For agents and scripts:** `taos-theme set-lock-wallpaper <id>|same`. `taos-theme get --json` adds `lockWallpaperChoice` (`same` or the chosen id) and `lockWallpaper` (the picture of your own that is shown, or empty).
- The lock screen always uses the dark version of a picture, because its text is light.
- If your own picture is no longer installed or cannot be read, the lock screen shows the desktop picture and Settings says so.

### Changed

- The password field of the desktop lock screen stands a little lower, so it no longer covers the taOS name in the picture.
- The sign-in screen shows the lock screen picture of the person selected there, when that person's public copy of the appearance settings exists (`/var/lib/taos/appearance/<uid>.json`). No install step creates that folder yet, so on a standard install the sign-in screen looks as before.

### Security

- The sign-in screen reads that public copy only when it is an ordinary file owned by that person: a link, a pipe or another person's file is ignored.

### Upgrade notes

- Nothing to do. Without a choice of your own, the lock screen now shows exactly the desktop picture, so with the taOS name when the desktop has it (before, the lock screen always left the name out). The running desktop uses the new wallpaper program after the desktop pieces are restarted or at the next sign-in; until then the lock screen shows the desktop picture.

# Lock screen picture (native desktop)

NOT compiled into the agent manual, like `repo/19`: read it in the repo.

The lock screen shows the desktop picture ("same", the standard) or a picture of its own, per person.

- Read: `taos-theme get --json`. `lockWallpaperChoice` is `same` or the chosen id; `lockWallpaper` is the own picture
  that is shown (empty when it follows the desktop, or the chosen one is not installed).
- Own picture: `taos-theme set-lock-wallpaper <id>`, with an id from `taos-theme wallpapers`. The id `<name>-plain` is
  the version without the taOS name. Clock and password field leave the name free, so both read well.
- Back to the desktop picture: `taos-theme set-lock-wallpaper same`.
- Exit status: 0 done, 1 refused (not installed, a path, cannot save), 2 wrong usage.
- A person does the same in Settings, Appearance, Lock screen.

The lock screen always uses the dark version. The sign-in screen follows a person's choice only where their public
appearance copy exists (`/var/lib/taos/appearance/<uid>.json`); a standard install does not create that folder yet.
Do not tell a person that the sign-in screen changed unless you have checked it.

### Fixed

- **A desktop update no longer goes back by itself because of the wallpaper.** On a PC with an older version, Settings >
  Software update installed the new version, said "The new version did not work (taos-kwin-wallpaper did not start), so
  the desktop went back to what you had", and returned to the old one, although the wallpaper was running. The updater
  already on the PC could not see the wallpaper after it had become a script. The wallpaper now runs through a small
  program (`taos-piece-host`) that every installed updater can see.
  - What to do: nothing special. Open Settings > Software update and install; it goes through in one go, from the older
    version and from the last one. A new installation has the program from the start and takes its next update.
  - If you go back to an older version afterwards, the wallpaper keeps running as it is until you sign out. Everything
    else changes over at once.
  - The wallpaper itself is unchanged: it still follows the theme and your screens at once.
- **The updater now sees every part of the desktop, scripts too.** It knew only one of them by name. The window bridge
  (`taos-kwin-bridge`) and the window button hook (`taos-window-session-hook`) are now restarted and checked with the
  other parts, so a fix in them works right after an update and not at the next sign-in. No app window is closed. A
  script counts only when it belongs to the system administrator, nobody else can change it, and it lies in the taOS
  folder. This part is in the `taos-update` package: a new installation has it, and a PC that only takes desktop updates
  keeps the updater it has, which works with this version as well.
- The updater knows the current list of desktop parts as one of ours, so on a new installation a later version can also
  take a part out of the list.

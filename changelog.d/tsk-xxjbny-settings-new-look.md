### Changed

- **Settings has the new look, and the same pages as the taOS desktop.** The web
  Settings app had its own order and names, so a setting was in another place on
  the web than on the desktop. Now both share one order: This desktop, Alerts,
  Connections, This computer; then the pages only the web has: People, Your data
  and More. On a phone or in a narrow window it is a list, then a page with a
  Back button (Escape works too).
- **Search finds every setting**, also by another common word: "dark mode" finds
  Light or dark, "reboot" finds Restart taOS. Enter opens the page at that
  setting; the arrow keys go through the results and the pages.
- **Pages with a new name or place.** Updates is Software update, Lock screen is
  Lock and screen, Wi-Fi and Bluetooth share one page, System Info is split into
  About (hardware) and Controller (local address, restart), Desktop & Dock into
  Dock and Desktop and windows. The wallpaper stands on Appearance. Links and
  notifications that open an old name still arrive at the right page.
- **Nothing is guessed.** A setting that could not be read says so and offers Try
  again, where a page used to stay on "Loading...", leave the setting out or show
  a default. A change that was not saved says so and shows the true value again.
- Right-click, long press or the menu key opens a menu on pages, networks, people,
  notification kinds, wallpapers and themes.
- Restoring a backup asks in a dialog of the app that names the file, instead of
  the browser's own question. Wallpapers are chosen in the same kind of dialog,
  readable in light themes too.
- All colours come from the theme, so Graphite, Ice, Warm and Mono work on every
  page, dark and light.
- **For agents and for upgrades (tsk-xxjbny).** No route was added, removed or
  changed, and nobody gets more or fewer rights: agents keep using the same API,
  for example `PUT /api/preferences/themes` and `/api/settings/lock`. Nothing to do
  on upgrade; every stored setting is kept.
- **Not in this change.** Displays, Sound, Apps, Graphics and memory, the side of
  the window buttons and pairing Bluetooth devices are only in the Settings of the
  taOS desktop: the web has no way to change them.

### Fixed

- "Restart server" in the taOS menu opens the page with the Restart button.
- Disconnecting a taOS account that did not work no longer looks as if it had.
- A restart that was refused no longer shows the restart progress.
- Appearance shows "not saved" only for the last choice: a slow answer about an
  earlier one no longer sets or clears it.
- Keeping a theme that could not be saved leaves the Keep / Go back bar open, and
  Go back returns to the theme and wallpaper from before.
- Dark, Light and Follow the day, and the wallpaper tiles, show each wallpaper in
  the right scheme, from small files instead of full-size ones.
- Going from another theme such as Indigo back to a colour set brings back the
  wallpaper that set had.
- Words on accent buttons and counters in GitHub, Mail and Projects can be read in
  all colour sets, dark and light.
- With reduced effects, light colour sets keep their own background colour instead
  of a cool white.
- The chosen tab in pill-shaped tab bars has a line round it, so it shows in light.
- A theme that could not be saved is still said, and can still be kept or undone,
  after you leave Appearance and open it again, also when it was applied in the
  Store. An older save that fails no longer speaks for a newer choice, and a late
  one no longer closes the preview you are looking at.
- With an installed theme in use, previews wait until that theme has been read,
  so Go back can return to it.
- Switches and menus stay off while their own save runs (Memory, Notifications,
  the two update settings), and Disconnect cannot be pressed twice. A late answer
  no longer replaces a newer one (Account, Software update), and a release channel
  you picked is not put back.
- Rows that only have a menu (shortcuts, Bluetooth devices, About, logs) can be
  reached with Tab; Enter, Space or the menu key opens the menu.
- On a phone, a setting opened from the search keeps the focus.
- A new or reset invite code that did not arrive intact is said, not shown empty.
- The People list shows your new name right after you save it.
- The result of Rebuild is shown also when the version could not be read.
- The search finds "accounts", and a link to a page that does not exist opens
  Appearance instead of breaking the window.
- Choosing again a theme that could not be saved shows it, even after you looked
  at another one, and Go back still returns to the theme from before. Going back
  from another preview keeps the warning about the one that was not saved.
- A theme you choose while the desktop is still loading stays chosen.
- An older answer no longer undoes an update setting you just saved, hides a
  newer version check, or brings back a finished start or conversion (Offline
  model, Memory store).
- "Saved" is not shown for a name or email you changed while it was saving.
- After a theme that could not be saved you can look at others: Go back returns
  to it, with its warning and Keep, and Go back once more returns to the last
  saved theme, also when a second theme could not be saved either.
- A controller that takes longer than the time between two checks is still heard
  (Wi-Fi, Bluetooth), and a read that only failed no longer throws away an
  earlier answer that worked.

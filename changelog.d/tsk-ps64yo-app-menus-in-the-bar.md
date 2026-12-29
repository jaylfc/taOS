### Added

- **The native desktop's top bar shows the focused app's menus.** After the taOS button stands the
  app's name in bold, then its menus. The name opens a small menu: About and Settings where the app has them, Hide,
  Quit. Titles that do not fit fold into one ">>" menu. Every screen's bar shows the focused app; a menu opens on
  the screen you click.
  - Every taOS app has File, Edit, View, Window and Help, and can add its own menus. While the bar shows them the
    window draws none of them; when the bar does not show them (no bar, the setting off, a window it cannot match)
    they are behind a "..." button in the title bar.
  - Qt and KDE programs on Qt 6.9 or older (the ones Debian 13 ships) show their own menu bar there.
- **Status icons** of running programs stand in the bar before the clock: click to use, right click or the Menu key
  for the menu, middle click for the second action, a dot when one asks for attention.
- **Settings > Desktop > Top bar** switches the menus and the icons on or off and orders the icons. The file is
  `~/.config/taos/bar.json`.
- **Keyboard:** Meta+F10 goes to the first menu from any program, F10 or a tapped Alt in a taOS app; Left and Right move between menus, Up and
  Down between rows, Enter runs, letters jump, Escape goes back and returns the keyboard to the window. Alt
  combinations stay with the app.
- **For agents:** `taos-bar menu list|press|focus`, `taos-bar status list|menu|press|activate|secondary` and
  `taos-bar prefs [set ...]`.

### Upgrade notes

- Nothing to do. Both are on by default. taOS apps and status icons find a bar that starts after them. A Qt program
  decides where its menu goes when it starts: restart it if it started before the bar.

### Known limitations

- Programs on Qt 6.10 or newer (other than taOS apps), GTK programs and programs that export nothing get the small
  menu under their name only. Their menus would need a KWin permission that also allows controlling every window,
  which the bar does not ask for.
- F10 and a tapped Alt work in taOS apps; in other programs those keys stay the program's own (use Meta+F10).
- Menus of programs in containers and app groups are not shown.
- The phone session shows neither menus nor status icons.
- A Qt program that already gave its menu to the bar may have no menu after the menus are switched off, until it is
  restarted.
- A taOS app with two windows that the bar cannot tell apart keeps both windows' menus behind their own buttons.
- If another program already provides status icons or menus when the bar starts, the bar does not take over later.
- Nothing is shown or pressed while the desktop is locked.

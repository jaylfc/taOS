### Added

- **The native desktop's top bar shows the focused app's menus.** After the taOS button stands the
  app's name in bold, then its menus. The name opens a small menu: About and Settings where the app has them, Hide,
  Quit. Titles that do not fit fold into one ">>" menu. Every screen's bar shows the focused app; a menu opens on
  the screen you click.
  - Every taOS app has File, Edit, View, Window and Help, and can add its own menus. While the bar shows them the
    window draws none of them; when the bar does not show them (no bar, the setting off, a window it cannot match)
    they are behind a "..." button in the title bar.
  - **Menus of other programs too** (Settings > Desktop > Top bar, off by default): Qt and KDE programs on Qt 6.9
    or older (the ones Debian 13 ships) then show their menu bar in the top bar. Off because programs on Qt 6.10
    or newer would have no menu anywhere while it is on.
  - Where the bar cannot tell which of a program's windows a menu belongs to, it is offered under the app's name
    as "Menus of <app>'s other windows".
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

- Nothing to do. App menus and status icons are on by default, menus of other programs off. taOS apps and status
  icons find a bar that starts after them. With other programs' menus on, a Qt program decides where its menu goes
  when it starts: restart it if it started before the switch.

### Known limitations

- With "Menus of other programs too" on, programs on Qt 6.10 or newer (other than taOS apps) have no menu
  anywhere until it is switched off and they are restarted. Showing their menus would need a KWin permission that
  also allows controlling every window, which the bar does not ask for.
- GTK programs and programs that export nothing get the small menu under their name only.
- F10 and a tapped Alt work in taOS apps; in other programs those keys stay the program's own (use Meta+F10).
- Menus of programs in containers and app groups are not shown.
- The phone session shows neither menus nor status icons.
- A program that already gave its menu to the bar keeps it there after a switch is turned off, until it restarts.
- A taOS app with two windows that the bar cannot tell apart keeps both windows' menus behind their own buttons.
- If another program already provides status icons or menus when the bar starts, the bar does not take over later.
- Nothing is shown or pressed while the desktop is locked, or for a window that asks not to be captured.

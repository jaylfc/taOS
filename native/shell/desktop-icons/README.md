# Desktop icons (`taos-desktop-icons`)

The icon desktop of the native taOS session: Home, Trash and everything in `~/Desktop`, laid out on a grid over the
wallpaper, with the shared rich context menu, rename in place, drag to move, and a CLI and socket so an agent can do
everything a person can.

## How it sits in the session

* One layer-shell surface per output: layer **bottom** (above the wallpaper, below every window), namespace
  `taos-desktop-icons`, anchored to all four edges, exclusive zone 0, keyboard on demand. Bottom rather than
  background because KWin stacks background surfaces by creation order: the wallpaper restarting would cover the
  icons. On bottom they survive a wallpaper restart, stay out of the window switcher, the taskbar and KWin's Overview.
* Only the primary output shows items; other outputs carry an empty surface so right click still opens the desktop
  menu there.
* Menus and the Properties card open on a second, short-lived surface on the overlay layer (exclusive keyboard), so
  they stay above windows and take the keys while open.
* Started by `taos-shell-session` like every other component: it is in the KWin profile's `TAOS_SHELL_COMPONENTS`
  (`native/kwin/profiles/desktop/shell.env`). `install-desktop.sh` installs it when the shell build has it.

## What a person can do

| Action | Mouse | Keyboard |
|---|---|---|
| Select | click; Ctrl+click adds; Shift+click a range; drag on empty space for a rubber band | arrows; type the first letters of a name |
| Select all | | Ctrl+A |
| Open | double click (or single click with `click: "single"`) | Enter |
| Rename | slow second click on the name, or the menu | F2; Enter keeps, Escape cancels; a rename started from the CLI closes an open menu first |
| Move | drag to any free cell (positions are kept per output) | |
| Move into a folder, Home or Trash | drop on it (it lights up while it can take the drop) | |
| Move to Trash | menu | Delete |
| Copy | menu | Ctrl+C (the file manager can paste it) |
| Paste | desktop menu | Ctrl+V |
| New folder | desktop menu | Ctrl+Shift+N |
| Properties | menu | Alt+Enter |
| Menu | right click | Menu key or Shift+F10 |

The desktop menu has New folder, Paste, Arrange by (Name, Kind, Date modified, None, and a Keep arranged switch),
Icon size (Small, Medium, Large), Show desktop icons, Change wallpaper and Display settings. A file's menu has Open
(the header row), Open with (the apps for that type, or for its parent type when it has none: a Markdown file
is offered the plain text editor), Rename, Copy, Move to Trash and Properties. The Trash has Open and Empty
Trash, which asks first in the row itself. A refused action (a name that exists, a name with a slash) says why
where it happened; nothing fails silently.

## Settings

`~/.config/taos/desktop-icons.json` (`TAOS_DESKTOP_ICONS_CONFIG` overrides the path). The component watches it, so
an edit applies at once. Keys: `enabled` (the surfaces exist), `show` (icons drawn; the menu still works when off),
`iconSize` (`small`, `medium`, `large`), `sort` (`name`, `kind`, `date`, `none`), `keepArranged`, `click`
(`double`, `single`), `start` (`top-right`, `top-left`), `labels` (`shadow`, `plate`), `showHome`, `showTrash`,
`positions` (per output, per item: the cell it was dragged to). Unknown or bad values fall back to the defaults.

**Desktop view.** The shared `mode` key of `~/.config/taos/desktop.json` (`$TAOS_DESKTOP_CONFIG` overrides; read and
watched through `native/shell/common/desktopview.h`, a 50 ms debounced folder watch, never polled) picks the desktop
layer: `icons` (or a missing file, key or any other value) maps these surfaces, `overview` unmaps them so the overview
board has the desktop alone. Meta+Alt+O (or `taos-overview-desktop toggle`) flips it. This component only reads the
key. `taos-desktop-icons status` shows the view and what is on screen (`layer=shown mode=icons surfaces=1/1`).

The folder shown is `~/Desktop` (the XDG desktop directory; `TAOS_DESKTOP_DIR` overrides it).

## CLI (the agent path)

```
taos-desktop-icons list [--json]           items with kind, cell and path
taos-desktop-icons open <item>...          open as a double click would
taos-desktop-icons rename <item> <name>    refuses an existing name (exit 1, the reason on stderr)
taos-desktop-icons trash <item>...
taos-desktop-icons new-folder [name]
taos-desktop-icons arrange <name|kind|date|none>
taos-desktop-icons show | hide | toggle    the icons; the surface stays
taos-desktop-icons enable | disable        the whole desktop layer
taos-desktop-icons status | get <key> | set <key> <value>
taos-desktop-icons menu [item] [--json]    the menu rows a person would see, with ids and enabled state
taos-desktop-icons run <row-id> [item]     run a menu row by id
taos-desktop-icons select <item>           on screen (needs the running desktop)
taos-desktop-icons menu-open [item]        open the menu on screen
taos-desktop-icons rename-begin <item>     start a rename on screen
taos-desktop-icons properties <item>       open the Properties card
```

`<item>` is a name, a file name in `~/Desktop`, a key (`home`, `trash`, `file:<name>`) or a path. Exit codes: 0 done, 1 refused (reason on stderr), 2 usage.
The on-screen verbs go through `$XDG_RUNTIME_DIR/taos-shell/desktop-icons.sock` (one line in, one line out).

## Tests

`ctest -R 'test_icon|test_desktop'` runs six suites: the grid, the settings file, the item scan and the file
operations (rename, trash into this home's Trash, new folder, move, copy), the menu rows and their actions, the CLI
end to end, and the QML desktop under the offscreen platform (select, keys, rename, drag, delete).

## Not yet

Removable drives on the desktop; drag and drop to and from other apps; Open with "Choose another app"; a full
Properties window; moving icons with Ctrl+arrows; a touch layout; rows in Settings for these options.

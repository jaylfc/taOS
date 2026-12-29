# The native desktop's top bar: app menus, the Window menu and status icons

The top bar shows the focused app's name, its menus and the status icons of running programs. An agent with a
terminal on that desktop, as the person's own user, can read and press them:

    taos-bar menu list                       # JSON: app, serial, menus, rows with id, enabled, reason
    taos-bar menu press <serial> <row id>    # the serial from the list; refused after a change of window
    taos-bar menu focus
    taos-bar status list
    taos-bar status menu <id>                # then: taos-bar status press <id> <row id>
    taos-bar status activate <id> | secondary <id>
    taos-bar prefs
    taos-bar prefs set global-menu on|off | foreign-menus on|off | status-icons on|off | status-order a,b

Every focused window has a `Window` menu (some apps list their own rows above it). Its row ids do not change:
`win.minimise`, `win.maximise` (Full Size; pressing it again restores, `checked` says which), `win.desktop:<id>`
(under `Move to Desktop`), `win.screen:<name>` (under `Move to Screen`), `win.close`. `win.close` asks the program,
which may stay open (unsaved work): check the window list afterwards, and never treat `ok` as closed. A row with
`enabled: false` says why in `reason` and is refused. These rows act on the focused window only; for another
window, focus it first or use `taos-window`. They are missing when the compositor has not given the bar the right
to manage windows.
`foreign-menus` (off unless chosen) puts the menu bars of Qt programs up to 6.9 in the top bar; while it is on,
programs on Qt 6.10 or newer have no menu at all until it is off and they are restarted. Say so before turning it
on for someone.

Every command answers on one line and exits 1 with the reason when refused. All are refused while the desktop is
locked. A list can be empty for a menu that fills only when opened: ask again. The phone session has neither.

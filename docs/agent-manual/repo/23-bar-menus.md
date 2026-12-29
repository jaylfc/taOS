# The native desktop's top bar: app menus and status icons

The top bar shows the focused app's name, its menus and the status icons of running programs. An agent with a
terminal on that desktop, as the person's own user, can read and press them:

    taos-bar menu list                       # JSON: app, serial, menus, rows with id, enabled, reason
    taos-bar menu press <serial> <row id>    # the serial from the list; refused after a change of window
    taos-bar menu focus
    taos-bar status list
    taos-bar status menu <id>                # then: taos-bar status press <id> <row id>
    taos-bar status activate <id> | secondary <id>
    taos-bar prefs
    taos-bar prefs set global-menu on|off | status-icons on|off | status-order a,b

Every command answers on one line and exits 1 with the reason when refused. All are refused while the desktop is
locked. A list can be empty for a menu that fills only when opened: ask again. The phone session has neither.

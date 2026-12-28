# taos-power-menu

The small window behind the phone's power key: Restart, Power off, Cancel. `taos-power-key` (jaylfc/taOSmobile) starts it
after a 1.5 s hold. No session starts it by itself.

    taos-power-menu show | hide | status

| Command | What it does | Exit |
| --- | --- | --- |
| `show` | asks the lock, opens the menu and stays until it is closed. A second `show` finds the first and leaves | 0 closed, 3 locked or no answer from the lock, 1 it could not start |
| `hide` | closes the menu, also one that is still opening | 0, also when there is none |
| `status` | prints `{"open":true}` while the window is on the screen, else `{"open":false}` | 0, also when there is none; 1 when a menu is there but does not answer |

There is no daemon to keep running: `show` is the menu. It holds `$XDG_RUNTIME_DIR/taos/power-menu.lock` while it lives
and answers the other commands on `power-menu.sock` beside it, before it loads its window.

**The lock.** Nothing is offered at the lock screen. `org.freedesktop.ScreenSaver.GetActive` has to answer false within
3 s; true, an error or silence means no menu. It follows the lock (`common/lockwatch.h`) from its start to its end: a
lock that comes, or a lock service that goes away, closes the menu or stops one that is still opening.

**The taps.** The first tap on Restart or Power off asks, the second on the same button within 5 s does it
(`systemctl reboot`, `systemctl poweroff`). A held key counts once. When the command fails the menu stays and says so. A tap
beside the card, Escape and Cancel close it.

`TAOS_POWER_MENU_CMD` replaces `systemctl`. **Set it in every test**, or the second tap restarts your machine.

| Part | What |
| --- | --- |
| `src/menu.cpp` | the rules, without a window |
| `src/ipc.cpp` | lock file and socket |
| `src/host.cpp` | the layer-shell surface (overlay, whole screen, keyboard) |
| `tests/tst_powermenu.cpp` | rules, taps and the program, on a private bus with a stand-in lock |
| `tests/shots.cpp` | `taos-power-menu-shots <dir>`: pictures, dark and light |

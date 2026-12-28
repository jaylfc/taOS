# `taos-piece-host`: the process behind a desktop piece that is a script

`taos-piece-host PROGRAM [ARG...]` runs a script as its child and stands in for it. One small C file, no Qt.

**Why.** The desktop updater restarts the shell pieces and checks that each one it saw before is there again. The updaters
already installed (every version up to and including ffcf68c) count a piece as running only while its executable lies
under `/opt/taos`. A script's executable is the system's Python or sh. When the wallpaper changed from a program to a
Python script, those updaters lost sight of it and every update went back with "taos-kwin-wallpaper did not start". Their
code cannot be changed on the computers it is on, so the piece has to look the way they expect.

**What it does**

- passes TERM, HUP, INT, QUIT, USR1 and USR2 on to the script;
- ends when the script ends, with the same exit status, or by the same signal;
- when it is killed, even with KILL, the kernel sends the script TERM, so nothing is left behind.

**Who uses it.** `taos-kwin-wallpaper`. The supervisor starts the script by its usual path; the script then becomes
`taos-piece-host` with itself (`--hosted`) as the child. It finds the program from its own place
(`../../shell/bin/taos-piece-host`) and runs by itself when it is not there or cannot run.

**Where it lies.** `/opt/taos/shell/bin`, one of the `inner_pieces` of `native/install-desktop.sh`: it comes with the
native bundle on a fresh install and with every update, and has no command in `/usr/local/bin`. It must not go to
`/opt/taos/kwin`: an update takes that folder from the session package, which carries no compiled program.

**It has to stay.** While a desktop runs a piece through it, an update to a version without it is refused ("would no
longer start taos-kwin-wallpaper"). `native/ci/check-bundle-components.py` stops a bundle that lacks it.

**A new piece that is a script** needs this program only when an installed updater saw that piece as a compiled program
before. The updater of this version sees scripts too.

Tests: `native/update/tests/test_piece_host.py` (signals, status, no orphan, the wallpaper itself) and
`test_upgrade_d621bf0.py` (the published updater judges these pieces, forward and back).

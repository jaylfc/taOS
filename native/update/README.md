# The native desktop updater (`taos-desktop-update`)

What Settings > Software update drives. Python standard library only; installed in `/usr/lib/taos/update`
by the `taos-update` package. It is the desktop provider of the planned updates engine.

## What may be installed

Only a build our CI attested: `update-manifest.json` with a GitHub build attestation of
`.github/workflows/native.yml` at `refs/heads/native`, trigger `push`, checked with cosign against
`trusted_root.json` (the public Sigstore roots; works offline). The predicate type and subject are checked by
`verify.py` itself because cosign 2.5.0 does not enforce `--type`. A build number at or below the installed one
is never offered or installed. There is no unsigned install.

The expected origin (repository, ref, workflow, trigger, download address and tag prefix) is one frozen value in
`config.py` (`Origin`, with the desktop as `DESKTOP`). `verify.py` reads it from the config, so a different origin
needs a different `Origin` value, not a change to the checks.

## Modules

| File | Job |
|---|---|
| `config.py` | fixed origin and paths; no caller or environment variable changes them |
| `manifest.py`, `verify.py`, `fetch.py` | what is offered, whether it is ours, downloading it |
| `check.py`, `status.py` | the read-only verbs, `installed.json`, `state.json`, `history.jsonl` |
| `apply.py`, `switch.py` | install and go back as one journalled transaction; `recover` at boot |
| `layout.py`, `unpack.py` | version folders, adoption, local pieces; the safe unpacker |
| `temperature.py` | pacing against the drive's own warning temperature |
| `restart.py`, `prove.py` | restart only the shell pieces and check them; try local pieces and the login screen first |
| `session.py`, `repair.py`, `components.py` | the session package (dpkg's `/opt/taos/kwin`) and the component list |
| `signins.py` | which starts count as a failed sign-in: reading greetd's own log lines and the judgement on them |
| `trial.py`, `unattended.py` | the sign-in trial (armed at the switch, judged at boot); the watch on the first sign-in |
| `signedout.py`, `undo.py` | an install with nobody signed in; what Go back reads out of the undo folders |
| `caller.py`, `cli.py`, `polkit/`, `systemd/` | who may call, the verbs, the recovery unit |

## What is restarted

The shell pieces with a supervisor, except the one-shot ones (`taos-session`, `taos-plugins`, `taos-setup`,
`taos-polkit-agent`): a clean exit is final for those, so they are neither restarted nor waited for and change
over at the next sign-in. `taos-session sso` stopped by a signal ends by that signal, so it is started again.

A piece is ours when its executable lies under `/opt/taos`, or when it is a script there that the system's Python or sh
runs (`taos-power`, the window bridge, the session hook). The script must be a plain file, owned by root, not writable by
others, and under `/opt/taos` after every link is followed. No piece is named in the code. The bridge and the hook are
therefore restarted with the rest; restarting the bridge loads its KWin scripts again.

**The updater that judges a new version is the one already installed**, and a desktop update does not replace the
`taos-update` package. Updaters up to ffcf68c see only executables under `/opt/taos`, and `taos-power`. A piece they saw
before the restart must be visible to them after it, or the update goes back: so a piece that was a program and becomes a
script has to run through `taos-piece-host` ([its README](../shell/piecehost/README.md)), as the wallpaper does. After a
Go back to a version without that program the wallpaper is left running until the next sign-in.

## Disk and layout

`/opt/taos/versions/<sha7>-<build>/{shell,apps,qt}`, `/opt/taos/current` points at one, `/opt/taos/{shell,apps,qt}` point
into `current`. The first update moves a hand or package install into this shape; a file is shared (hard linked) only when root
owns it and nobody else can write it, anything else is copied as root's own, so no user keeps a way into a verified
version. Links outside the version folders are saved and put back as links; the
original folders are kept in `/opt/taos/pre-update`. A first install that does not go through (failed check,
full disk, pieces that do not start, power cut) puts those folders back under their own names. A saved copy beside a program (`taos-bar.before-pairing`) is carried and never run. Files a release never shipped (local pieces) are carried
into the next version. A version folder that is current, previous or has a program running from it is never removed
or written again (a second try takes `-2`); folders named by commit alone, from before, keep working. `/etc/taos`, home folders and anything dpkg lists are never written file by file.

## The component list

`installed.json` keeps the list each version shipped. A list of the person's own is kept at the next update and gets
only pieces that are new since that list, so one they removed stays removed.

## Before the switch

The login screen (`/opt/taos/greeter`) is not part of a version but loads `/opt/taos/qt`. Its `--demo` is run
offscreen against the new Qt, as `nobody` in a folder only `nobody` can write, for 5 seconds; if it ends or logs a Qt error nothing is changed.

## With nobody signed in
`install` works with only the login screen running (`sudo /usr/lib/taos/update/taos-desktop-update install <commit>`).
Signed out means no shell piece that stays running is running for anybody (one-shot pieces do not count).
**Refused before the download:** asked through `pkexec` (an account without root on the command line: the message says
what to run; the polkit rule is the same as before); the first update of a computer (nothing shows what its desktop
runs); and sign-in files that cannot report a sign-in when no new session package comes with the update.
**Before the switch:** the login screen and every program in the new `shell/bin` and `apps/bin` are started offscreen
as `nobody` against the new version's own Qt. **After it,** the login screen is tried again on the files in place and
the two shell scripts of the session package are parsed; a failure goes back at once. The running login screen is left
alone: `greeter-native` resolves `/opt/taos/qt` at every start, so the next one uses the new files, the one running has
its libraries loaded, and `prune` keeps a version folder some process has mapped. Restarting greetd would take the
login screen away from a person typing at it.
**The trial.** Every signed-out install goes on trial, with or without a new session package. Nobody is named: any
person's sign-in can confirm it. State and history say "Installed. It starts at the next sign-in.", later "It started
at the sign-in." or "It did not start at the sign-in, so the desktop went back to what you had."
| When | What happens |
|---|---|
| a person's greetd session opens and the desktop starts | the proof file: confirmed, the trial ends |
| that session ends with no proof | `taos-update-trial.service` puts the earlier version back at once |
| the login screen exits without a session and none opens again within a minute, or it exits three times in two minutes (not while the computer is going down) | the same |
| the next start, after a session with no proof | the boot unit puts it back, first start |
| the next start, the login screen up for ten minutes and nobody tried | not counted (the tenth start still ends it) |
| any other start | counted; the third puts it back |
| power cut before the commit | `recover` goes back; after the commit the trial simply goes on |

A second update before any sign-in keeps the way back to the version somebody did sign in to, both for the trial and
for "Go back" (`previous.undos` in `installed.json` lists the changes in between; the oldest saved copy wins). The
watch follows greetd's lines (`journalctl -f`, from the arming on) and runs only while `unconfirmed.json` exists; it
counts only a session it saw open. A signed-in update is not watched and keeps its three starts.

**Limit: the proof is the session start, not each piece.** A new version whose top bar (or any other single piece)
stops at once is **kept**: the sign-in is confirmed as soon as the supervisors are started. The supervisor restarts
the piece (after 1, 2 and 5 s, then every 30 s), gives up after 10 failures in 5 minutes and tries again 5 minutes
later. It then sends "A part of the desktop stopped" with `notify-send`, which no taOS package installs: on a computer
set up by `distro/setup.sh` **the person sees no message**, the piece is just missing. "Go back" is the way out
(Settings > Software update, or `sudo /usr/lib/taos/update/taos-desktop-update back`). A session program that is
broken does go back.

A login screen that dies at once can use up greetd's restarts (five in 30 s) before the way back is over. The
watcher then clears that and starts greetd again, only if systemd had given up on it.

## Who may call

`pkexec taos-desktop-update install <commit>` and `... back`: no password for a member of `sudo` whose session
is the active one on seat0 (`polkit/49-taos-update.rules`, asking `owns-seat`); an administrator password for
anyone else. There is no other verb that changes anything except `recover`, which the boot unit runs.

## A desktop that does not have it yet

The ISO and `distro/setup.sh` install the `taos-update` package. For a hand-installed desktop, once, as root:
`sh first-install.sh taos-update_*_all.deb <commit>`, naming the build you mean to install (40 characters). It
installs the package and runs the same verified `install` of that commit and no other; there is no second route.
Both show apt's plan first, never remove a package, skip Recommends and wait for another apt. A failed first install
takes `taos-update` out again, but the packages apt added for it stay installed. Over ssh there is no seat: the shell pieces to restart are found by the supervisors' pid
files under `/run/user/*/taos-shell` (the only user running them, else the owner of the seat0 session).
A "Set up updates" button for other machines is designed and not built.

`taos-polkit-agent` starts the password window without the taOS Qt variables and, on Wayland, names the Wayland
platform (ukui-polkit otherwise asks for X11). A first install refuses when it cannot read the new component list
or cannot find the running desktop. `first-install.sh` refreshes the package lists before it installs.

## Way back and limits

A cut-off package step is finished with `dpkg --configure` of `taos-desktop-session` (and what it was waiting for)
only, keeping changed config files and asking nothing; another broken package on the machine blocks nothing. If the
session package itself cannot be configured, everything else is put back, the run fails and the history says so; the
next update installs it anew (over a half set up copy of the same version with `dpkg -i`, which apt cannot do).

Going back after a failure puts `current` back first, leaves alone what already matches, and tries every other step
even when one fails (full disk, `dpkg` timing out). The journal stays until all are done; `recover` at the next start,
or the next try, does the rest. Each finished switch keeps the last three undo folders and removes the older ones, so
the folder a cut left half done still has what it needs and the rest do not pile up. "Go back" pressed again after a
cut that already finished the go back says it is back on the earlier version, not that there is no earlier version.

"Go back" goes one version (after updates nobody signed in to, to the last one somebody did). With nobody signed in (no shell piece that the earlier version has is running; one-shot
pieces do not count) there is nothing to restart or check: it switches anyway, also over ssh as root, says "Nobody was
signed in, so it starts at the next sign-in", and a cut in the middle is finished, not undone. A signed-out Go back
starts no trial and ends a pending one. An update with nobody signed in is described above.
A running piece that the version being started has no program for is left running and not waited for, in either
direction; it ends at sign-out. An install refuses, before the switch, when such a piece is still in the new
component list: the update would otherwise pass with a piece the person still expects to run and cannot restart. A
new session package applies at the next sign-in; `taos-kwin-session` says when one
started the desktop, and a package that lacks that line is refused. If nobody's desktop starts in the
two boots after it, every file the old or new package lists (and all of `/opt/taos/kwin`) is put back. The boot
guard puts the session files, the files outside the version folders, `/opt/taos/current` and the record from before
the change back, newest txn first, and removes the guard last, so a cut is repeated at the next boot. Only the
sign-in of the user whose desktop was updated counts (the file must be theirs). The trial starts before the change is
committed, and a second change before anyone signs in keeps the copy from before the first. "Go back" goes on the
same trial as an update, but only when the sign-in file then installed can report a sign-in; session files from before
the updater cannot (nor can a missing or unreadable one), so nothing is put on trial and the history says so; after a boot has put the files back, "Go back" no longer offers the session files nobody
could sign in with. The folder the sign-in writes into belongs to that user alone. Going back restores files, not dpkg's version number; the next update therefore installs the session package again even when the number matches.
A start does not count as a failed sign-in when the system log of that start proves nobody tried: greetd's own
lines (trusted fields only, `_UID=0` with `_COMM`/`_EXE` greetd, no unit filter so the session scopes' close
lines are read) show no attempt by the trial's person, and one session greetd opened (the login screen's own,
or another person's) stayed open ten minutes or more in one piece. A session that never closed, a login screen
up when the power goes, ends at the last line of that boot; a close is paired with the open of the same
person, and an open with no close of its own ends at the earliest later close of anybody, never at a longer
reading. The judge reads the start that just ended (the boot id the guard holds), from the cursor of the
install's own start on. If the boot id or the cursor could not be read while arming, the guard stores null,
the log says so, and the start of the install counts; the starts after it are judged as usual. In doubt it
counts, and at the tenth start the old files come back in any case.
Windows open during an update keep their version (wrappers and `taos-shell-session` fix the Qt folder at start);
ones opened before the first update were not pinned and should be reopened.

Tests: `python3 -m pytest native/update/tests` (fake root, fake release server, fake cosign). Add
`TAOS_UPDATE_PROCESS_TESTS=1` only in a throwaway container: those tests end processes. Run as root there to include
the test with another user's files. `test_pieces_seen.py` fails when a piece named in a `kwin/profiles/*/shell.env` would
not be seen; `test_upgrade_d621bf0.py` lets the updater published in d621bf0 (`tests/fixtures/updater-d621bf0`, unchanged)
judge the pieces of this tree with real processes in a private root. They need a C compiler.

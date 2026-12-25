# Updates and Privacy

<!-- Update flow, anonymous install ping, and how to answer privacy questions. -->

## Updates (and the privacy question)

- taOS checks for updates about once an hour and shows a notification when one is ready. Install it via Settings then Updates then Install Update.
- The update check reports an anonymous install count to taos.my: a random ID, version, and platform. No names, emails, or IP addresses are stored. Turn it off in Settings or with `TAOS_NO_UPDATE_PING=1`. Updates keep working either way.
- If a user asks "is taOS phoning home": answer yes, exactly one anonymous update-and-count ping, how to turn it off, and that updates do not depend on it.

## The graceful-stop files at update time

Every update also refreshes two root-owned files the controller installs: the
graceful-stop script (`/usr/local/bin/taos-graceful-stop`, the unit's `ExecStop`
target) and the no-drain drop-in next to the unit
(`10-taos-no-drain-on-restart.conf`). Together they make a controller restart
keep the agents' work instead of draining them; only a real shutdown or reboot
drains.

The controller runs as an unprivileged account (`User=taos`), so it cannot write
`/usr/local/bin` or `/etc/systemd` itself. When the update cannot write those
files, it does not fail and does not silently skip: it hands the refresh to the
root maintenance runner (`/usr/local/sbin/taos-maint`), which applies the signed
`stop-artifacts-refresh` step. The Settings response then says the stop files
are "queued for the maintenance runner" instead of listing a Permission denied
error. The runner carries its own copies of the files, so it never reads or
executes anything from the install tree.

If the machine has no maintenance runner (an install that predates it, macOS,
Docker, a user-level service), the update says so plainly and Settings shows one
notice rather than a silent success. The owner turns the runner on once with the
command shown in that notice (see `maint/` and `scripts/install-maint.sh`);
after that, updates refresh the stop files by themselves.

The drop-in is derived from the installed unit's own `ExecStop` lines: it clears
the stop script's line and puts back every other `ExecStop` the operator added,
so a customised unit keeps its extra stop hooks.

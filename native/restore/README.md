# taos-restore

taOS session snapshot and restore: relaunch and placement of open windows, not
frozen process state. The snapshot holds catalogue references, never command
lines or paths, so it cannot become a way to run something at restore time.

    taos-restore save [FILE] | restore [NAME] [--locked] | snapshots | forget NAME

`save` writes a snapshot atomically (write, fsync, rename) as a 0600 file in
the 0700 directory `~/.local/state/taos/session/`, keeping the last 10 named
snapshots beside `current.json`. `restore` reads `current.json` (or a named
snapshot) with `O_NOFOLLOW` semantics, a 1 MB size cap and a strict schema that
denies unknown fields; anything else restores nothing and reports.

Per window the snapshot records the app identity as a catalogue reference
(native app id, site app id, app group plus app id, or a `tuiui` place), output
name and fallback order, virtual desktop, geometry, window state and stacking
order, plus an optional opaque `taos-app-state` resume value (4 KB cap, UTF-8
JSON, treated as untrusted by the receiving app).

Restore launches only catalogue ids the bridge knows: an entry carrying a
command line, a path, an unknown id, or an elevated terminal is skipped and
reported. An app-group container is started first if stopped, and never started
when the group is disabled or quarantined. Placement is applied by the bridge
when the window appears, matched by an activation token handed to the launch;
unmatched windows are left where KWin put them, and a missing output falls
back to the primary.

The restore report (launched, placed, skipped and why) is what `desk.status`
returns. While the session is locked the report holds only catalogue ids and
status or reason codes: never window titles, document paths, URLs or
`taos-app-state` values.

Elevated terminals are never snapshotted and never restored. `taos-app-state`
is defined here (4 KB cap, UTF-8 JSON, untrusted) and adopted by `taos-settings`
as proof.

## Safety

* Snapshot directory `~/.local/state/taos/session/` is mode 0700; files are mode 0600.
* Writes are atomic: temp file, fsync, rename, then fsync the directory.
* Reads open with `O_NOFOLLOW` (symlinks rejected), cap the file at 1 MB and
  validate the strict schema before anything is launched.

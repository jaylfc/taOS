### Added

- AI limits, collector side: the session collector now reads how much of your Claude Code and
  Antigravity CLI plans is used and sends it to your taOS. Nothing happens until AI limits is
  switched on for your account.
  - With the switch on, the collector sets the status line of each of these tools that is installed
    on the machine, by itself. You edit nothing. A status line you already had is saved and still
    runs, with the same input, output and exit code. Antigravity keeps its default line.
  - With the switch off, your old setting comes back, unless you changed it in the meantime, and the
    files taOS made are removed.
  - With several sessions open, the readings that still count are sent as they are, so taOS shows
    the same numbers as the sessions themselves report, in whatever order they were written.
  - Only the tool, the usage windows and the time are kept and sent. No sign-in token is read, no
    address of the tools' makers is called, and no path, model, e-mail or session id is stored.
  - A settings file that is not valid JSON, is a link or belongs to someone else is never touched;
    the collector's log says so once.
  - An edit another program makes to a settings file while the collector writes it is not written
    over. A `settings.json.taos-kept-<number>` file beside it is a copy the collector kept (on macOS,
    one at each change); compare it, take over what you miss and delete it.
  - Upgrading: update and restart the collector on each machine. It needs `python3` on the `PATH` of
    the tool. Older controllers and older collectors keep working with each other. Before rolling a
    collector back, switch AI limits off and keep the new collector running until your earlier
    status line is back (it needs to reach your taOS for that), then roll back.
  - Known limits: the numbers move only while a session gives answers; a project with its own status
    line, the tool's setting that disables hooks, and print mode (`claude -p`) give none. There is no
    ring in the dock and no switch in Settings yet.

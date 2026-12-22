### Fixed
- Fail-closed rm: removed `|| /usr/bin/rm -f` fallback; option parsing with `--`, `-f`, `-rf`; non-zero exit on trash-put failure without deleting file
- Sweep: changed from `mtime`-based to `.trashinfo` `DeletionDate`-based 30-day retention using Python 3 stdlib; configurable via `TAOS_TRASH_RETENTION_DAYS` and `TAOS_TRASH_DIRS`
- Removed `XDG_DATA_HOME=/var` global hijack; freedesktop default `$HOME/.local/share/Trash` used uniformly
- Removed `chmod 1777` on trash dirs; created with mode `0700`; legacy `/var/recycle-bin` left untouched

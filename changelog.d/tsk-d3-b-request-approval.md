### Fixed

- **rm shadow fails closed (recycle-bin-install.sh :64):** the shadow `rm` no longer falls back to `/usr/bin/rm -f` when `trash-put` fails — that permanently deleted files the recycle bin could not hold. On failure the file is now kept, an error naming the file is reported on stderr, and the wrapper exits non-zero. Permanent delete remains available explicitly via `/usr/bin/rm` or `TAOS_TRASH_DISABLE=1`.

- **Retention sweep ages items by .trashinfo DeletionDate (:74):** a trashed file keeps its ORIGINAL mtime (moves preserve it), so the old `find -mtime +30` sweep purged items deleted yesterday that happened to be old files, and kept items deleted last month that happened to be new files. The sweep now reads `DeletionDate=` from each `.trashinfo` as the authoritative age source, maps metadata to payload via the freedesktop `info/<name>.trashinfo <-> files/<name>` convention, removes the payload before the metadata (a failed payload removal keeps the item restorable), and fails closed: missing/unparseable `DeletionDate` => item kept, never purged. Filesystem mtime is used only for true orphans (entries in `files/` with no `.trashinfo`).

- **XDG trash root wiring (:34):** `XDG_DATA_HOME=/var` with no `/var/Trash` link meant trash-cli wrote items to `/var/Trash/` while the sweep and runbook looked at `/var/recycle-bin/` — trashed items were never purged. The installer now creates the `/var/Trash -> /var/recycle-bin` symlink (migrating any items already sitting in a real `/var/Trash` directory first), so trash-cli's `$XDG_DATA_HOME/Trash` resolves to exactly the documented bin layout.

- **chmod conditional on filesystem size (:29):** `chmod 1777` (sticky world-writable, /tmp-style) on small filesystems; `775` on large shared storage to avoid world-write there.

- **Design doc Section 0 updated:** added `## 0. Jay's rulings on global trash (2026-12-17)` to `docs/design/architecture-pivot-v2.md`, recording D1=A (zones A/B/C), D2=A (per-agent 2 GiB cap, fail closed + owner alert, never evict <30d), and D3=B (agent REQUEST + per-call Jay approval in the Decisions app; audit trail of who asked and who approved; never a standing grant, never silent).

- **GT card:** this fragment (`tsk-d3-b-request-approval.md`) records the D3=B decision mechanism for the Global Trash epic; GT1..GT6 remain held for the pause lift.

- **Tests:** `tests/test_recycle_bin_script.sh` upgraded from static greps to behavioural RED-FIRST coverage: a stubbed `trash-put` proves the shadow rm fails closed (file kept, error reported, non-zero exit), and a fixture bin proves the sweep ages by DeletionDate (including the old-mtime/fresh-deletion case), fails closed on unparseable dates, purges expired payloads before metadata, and only mtime-sweeps true orphans.

- **Known remaining (follow-up):** `app-catalog/agents/openclaw/scripts/install.sh` carries an inlined copy of the same pre-fix block and needs the identical fix (or to source the shared script).

- prio: 95 (free-lane card per a2a #12139)

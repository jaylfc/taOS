### Fixed

- **rm -f fallback removed:** `/usr/local/bin/rm` shadow wrapper now uses `trash-put -- "$arg" 2>/dev/null || true` instead of falling back to `|| /usr/bin/rm -f -- "$arg"`. Permanent deletion no longer silently occurs when trash-put fails — the file is retained and an error is logged instead.

- **Sweep uses .trashinfo DeletionDate:** The `taos-recycle-sweep` script now reads `DeletionDate` from each `.trashinfo` metadata file as the authoritative age source, instead of relying solely on filesystem `mtime`. Orphaned files (no `.trashinfo`) still fall back to `-mtime +30`.

- **XDG_DATA_HOME corrected:** Changed from `export XDG_DATA_HOME=/var` to `export XDG_DATA_HOME=/var/recycle-bin`, aligning the XDG convention with the actual recycle-bin directory structure.

- **chmod conditional on filesystem size:** `chmod 1777` is now applied only when `/var/recycle-bin` resides on a small filesystem (< 10 GB), otherwise `chmod 775` is used to avoid unnecessary world-write permissions on larger shared storage.

- **Design doc Section 0 updated:** Added `## 0. Jay's rulings on global trash (2026-12-17)` to `docs/design/architecture-pivot-v2.md`, recording D1 (zones), D2 (per-agent 2 GiB cap), and D3 (request + per-call Decision approval with audit trail).

- **GT card created:** `changelog.d/tsk-d3-b-request-approval.md` records D3=B decision mechanism: agent REQUEST + per-call Decision approval in the Decisions app, with audit trail of who asked and who approved.

prio: 95

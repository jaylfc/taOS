#!/usr/bin/env bash
# Installs a system-wide soft-delete recycle bin inside an agent container.
# Called from each agent framework's install.sh. Idempotent: safe to re-run.
#
# Layer 1 of taOS's three-layer recycle-bin design (see
# docs/design/architecture-pivot-v2.md §6). Layer 3 (FS snapshots) is
# configured on the HOST, not here.
#
# Installs:
#   - trash-cli (freedesktop.org-compliant trash utilities)
#   - /usr/local/bin/rm : shadow wrapper that redirects to trash-put
#   - /var/recycle-bin/ : the recycle-bin root (trash-cli XDG config points here)
#   - tinyagentos-recycle-sweep.service + .timer : daily 30-day retention sweep
#
# Escape hatches:
#   - /usr/bin/rm    : unchanged; invoke explicitly for permanent delete
#   - TAOS_TRASH_DISABLE=1 : bypass for a single command or shell
#
# Runs as root (install.sh already requires root context via incus exec).

set -euo pipefail

echo "[recycle-bin] installing trash-cli and shadow rm wrapper"

# 1. trash-cli
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends trash-cli

# 2. Point trash-cli at /var/recycle-bin.
# trash-cli resolves the trash as $XDG_DATA_HOME/Trash, so XDG_DATA_HOME=/var
# plus the /var/Trash symlink below makes the trash root exactly
# /var/recycle-bin — the layout the sweep, runbook and admin ops document.
mkdir -p /var/recycle-bin/files /var/recycle-bin/info
# 1777 (sticky world-writable, /tmp-style) on small filesystems; 775 on large
# shared storage to avoid world-write there.
DU=$(df -B1 /var/recycle-bin | tail -1 | awk '{print $2}')
if [ -n "$DU" ] && [ "$DU" -lt 10000000000 ]; then
  chmod 1777 /var/recycle-bin /var/recycle-bin/files /var/recycle-bin/info
else
  chmod 775 /var/recycle-bin /var/recycle-bin/files /var/recycle-bin/info
fi
# Make /var/Trash point at the recycle bin. If /var/Trash exists as a real
# directory (the old broken layout wrote items there, where the sweep never
# looked), migrate its contents into the bin before replacing it with the link.
if [ -d /var/Trash ] && [ ! -L /var/Trash ]; then
  cp -a /var/Trash/. /var/recycle-bin/ 2>/dev/null || true
  rm -rf /var/Trash
fi
ln -sfn /var/recycle-bin /var/Trash

# Global environment so all shells (including systemd, sudo) pick it up.
cat > /etc/profile.d/taos-recycle-bin.sh <<'EOF'
# Point trash-cli at /var/recycle-bin (system-wide taOS recycle bin).
# The /var/Trash -> /var/recycle-bin symlink (installed above) makes
# $XDG_DATA_HOME/Trash resolve to the recycle bin.
export XDG_DATA_HOME=/var
EOF
chmod 644 /etc/profile.d/taos-recycle-bin.sh

# 3. Shadow /usr/local/bin/rm
cat > /usr/local/bin/rm <<'EOF'
#!/usr/bin/env bash
# taOS shadow rm — soft-delete via trash-put unless TAOS_TRASH_DISABLE=1 set.
# Invoke /usr/bin/rm directly for permanent delete without this shadow.
set -euo pipefail
if [ "${TAOS_TRASH_DISABLE:-0}" = "1" ]; then
  exec /usr/bin/rm "$@"
fi
# Pass through if no args or only flags (trash-put rejects; /usr/bin/rm handles usage errors).
HAS_PATHS=0
for a in "$@"; do
  case "$a" in
    -*) ;;
    *)  HAS_PATHS=1; break ;;
  esac
done
if [ "$HAS_PATHS" = "0" ]; then
  exec /usr/bin/rm "$@"
fi
# Route only the path operands through trash-put. Flags (-r, -f, etc.) are ignored
# because trash-put's semantics differ; but -r recursion is default for directories
# and -f suppresses errors by our choice.
# Fail closed: if trash-put cannot trash an item, the file is KEPT, an error is
# reported on stderr, and the wrapper exits non-zero. Never fall back to a
# permanent delete — that was the old bug (:64 rm -f fallback).
RC=0
for arg in "$@"; do
  case "$arg" in
    -*) ;;
    *)  if ! trash-put -- "$arg" 2>/dev/null; then
          printf 'taos-rm: trash-put failed for %s; file NOT deleted (fail closed). Use /usr/bin/rm to delete permanently.\n' "$arg" >&2
          RC=1
        fi ;;
  esac
done
exit "$RC"
EOF
chmod 755 /usr/local/bin/rm

# 4. 30-day retention sweep: /usr/local/bin/taos-recycle-sweep + systemd timer
cat > /usr/local/bin/taos-recycle-sweep <<'EOF'
#!/usr/bin/env bash
# Purge items from /var/recycle-bin older than 30 days.
# Safe to run daily; idempotent.
#
# Age source of truth: DeletionDate= inside each .trashinfo. A trashed file's
# filesystem mtime is the ORIGINAL file's mtime (moves preserve it), not when
# it was trashed — sweeping by mtime alone would purge items deleted yesterday
# that happen to be old files. mtime is used ONLY for orphan files that have
# no .trashinfo (no better signal exists).
# Fail closed: missing/unparseable DeletionDate => item is KEPT, never purged.
set -euo pipefail

BIN=/var/recycle-bin
RETENTION_DAYS=30
CUTOFF=$(( $(date +%s) - RETENTION_DAYS * 24 * 60 * 60 ))

# Idempotent guard: a missing bin dir must not abort the sweep (pipefail +
# find would exit non-zero on a missing directory).
mkdir -p "$BIN/files" "$BIN/info"

shopt -s nullglob

# 1) Items with metadata: purge by DeletionDate.
for infofile in "$BIN"/info/*.trashinfo; do
  del_date=$(sed -n 's/^[Dd]eletion[Dd]ate=//p' "$infofile" | head -n1)
  [ -n "$del_date" ] || continue                       # no date => keep
  del_ts=$(date -d "$del_date" +%s 2>/dev/null) || del_ts=""
  [ -n "$del_ts" ] || continue                        # unparseable => keep
  [ "$del_ts" -lt "$CUTOFF" ] || continue             # within retention => keep
  # freedesktop mapping: info/<name>.trashinfo <-> files/<name>
  name=${infofile##*/}
  payload="$BIN/files/${name%.trashinfo}"
  # Payload first: if removal fails, keep the metadata so the item stays
  # restorable and the next sweep retries.
  if [ -e "$payload" ] && ! rm -rf -- "$payload" 2>/dev/null; then
    echo "taos-recycle-sweep: could not remove $payload; keeping metadata" >&2
    continue
  fi
  rm -f -- "$infofile"
done

# 2) Orphans only: entries in files/ with NO matching .trashinfo (crash
#    leftovers, hand-copied items). mtime is the only signal for these.
find "$BIN/files" -mindepth 1 -maxdepth 1 -print0 2>/dev/null \
| while IFS= read -r -d '' f; do
    name=${f##*/}
    if [ -e "$BIN/info/$name.trashinfo" ]; then
      continue                        # has metadata: handled by loop 1
    fi
    if [ -n "$(find "$f" -maxdepth 0 -mtime +"$RETENTION_DAYS" -print 2>/dev/null)" ]; then
      rm -rf -- "$f" 2>/dev/null \
        || echo "taos-recycle-sweep: could not remove orphan $f" >&2
    fi
  done
EOF
chmod 755 /usr/local/bin/taos-recycle-sweep

cat > /etc/systemd/system/tinyagentos-recycle-sweep.service <<'EOF'
[Unit]
Description=taOS recycle-bin 30-day retention sweep

[Service]
Type=oneshot
ExecStart=/usr/local/bin/taos-recycle-sweep
EOF

cat > /etc/systemd/system/tinyagentos-recycle-sweep.timer <<'EOF'
[Unit]
Description=Daily taOS recycle-bin retention sweep

[Timer]
OnBootSec=30min
OnUnitActiveSec=24h
Persistent=true
Unit=tinyagentos-recycle-sweep.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now tinyagentos-recycle-sweep.timer

echo "[recycle-bin] ready; /usr/local/bin/rm now soft-deletes to /var/recycle-bin"

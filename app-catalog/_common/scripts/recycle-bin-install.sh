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

# Layer 1 trash dirs with restricted permissions (0700), not world-writable
mkdir -p /root/.local/share/Trash/files /root/.local/share/Trash/info
chmod 0700 /root/.local/share/Trash /root/.local/share/Trash/files /root/.local/share/Trash/info
# Legacy /var/recycle-bin from older installs: do not chmod world-writable; leave as-is if present

# Global environment is NOT hijacked; freedesktop default $HOME/.local/share/Trash is used
# so trash-cli, trash-list, trash-restore, and trash-rm all agree.
:

# 3. Shadow /usr/local/bin/rm
cat > /usr/local/bin/rm <<'EOF'
#!/usr/bin/env bash
# taOS shadow rm -- soft-delete via trash-put unless TAOS_TRASH_DISABLE=1 set.
# Invoke /usr/bin/rm directly for permanent delete without this shadow.
set -euo pipefail
if [ "${TAOS_TRASH_DISABLE:-0}" = "1" ]; then
  exec /usr/bin/rm "$@"
fi
# Parse options: -- ends option parsing, after which every argument is a path operand.
# -f and -rf are intercepted: if supplied and path does not exist, skip silently.

FLAG_F=0
HAS_DASH=0

# Scan arguments for -- and -f/-rf
for a in "$@"; do
  case "$a" in
    --) HAS_DASH=1 ;;
    -f|-rf) FLAG_F=1 ;;
  esac
done

# Process each argument
for arg in "$@"; do
  case "$arg" in
    --) ;;
    -f|-rf)
      # -f/-rf before -- are intercepted flags; after -- are path operands
      if [ "$HAS_DASH" = "1" ]; then
        # After --, treat as path operand
        if [ "$FLAG_F" = "1" ] && [ ! -e "$arg" ] && [ ! -L "$arg" ]; then
          # -f was supplied and path does not exist; skip silently (POSIX rm -f behaviour)
          :
        else
          if ! trash-put -- "$arg" 2>/dev/null; then
            echo "rm: failed to move '$arg' to trash; refusing permanent delete" >&2
            exit 1
          fi
        fi
      else
        # Before --, -f/-rf are intercepted flags
        :
      fi
      ;;
    *)
      if [ "$HAS_DASH" = "1" ]; then
        # After --, every argument is a path operand
        if [ "$FLAG_F" = "1" ] && [ ! -e "$arg" ] && [ ! -L "$arg" ]; then
          # -f was supplied and path does not exist; skip silently
          :
        else
          if ! trash-put -- "$arg" 2>/dev/null; then
            echo "rm: failed to move '$arg' to trash; refusing permanent delete" >&2
            exit 1
          fi
        fi
      else
        # Before --, non-flag arguments are path operands
        if [ "$FLAG_F" = "1" ] && [ ! -e "$arg" ] && [ ! -L "$arg" ]; then
          # -f was supplied and path does not exist; skip silently
          :
        else
          if ! trash-put -- "$arg" 2>/dev/null; then
            echo "rm: failed to move '$arg' to trash; refusing permanent delete" >&2
            exit 1
          fi
        fi
      fi
      ;;
  esac
done

# If no -- was seen and all arguments are flags, fall through to /usr/bin/rm
if [ "$HAS_DASH" = "0" ]; then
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
fi
EOF
chmod 755 /usr/local/bin/rm

# 4. 30-day retention sweep: /usr/local/bin/taos-recycle-sweep (Python 3, DeletionDate-based)
# Safe to run daily; idempotent. Uses .trashinfo DeletionDate, not file mtime.
cat > /usr/local/bin/taos-recycle-sweep <<'EOF'
#!/usr/bin/env python3
"""taOS recycle-bin sweep: remove items past retention based on .trashinfo DeletionDate."""
import os
import sys
import datetime
import pathlib
import shutil
import configparser

# Configurable retention (env default 30 days)
try:
    RETENTION_DAYS = int(os.environ.get("TAOS_TRASH_RETENTION_DAYS", "30"))
except ValueError:
    RETENTION_DAYS = 30

# Configurable trash dirs (colon-separated, space-separated, or new-line separated)
TAOS_TRASH_DIRS_ENV = os.environ.get("TAOS_TRASH_DIRS", "")
trash_dirs = []
if TAOS_TRASH_DIRS_ENV:
    # Support both colon-separated (like PATH) and space/new-line
    for part in TAOS_TRASH_DIRS_ENV.replace("\n", ":").split(":"):
        part = part.strip()
        if part:
            trash_dirs.append(part)
# Add default dirs if not already specified
default_dirs = ["/root/.local/share/Trash"]
# Add /home/*/.local/share/Trash - we'll check /home for dirs
for home_dir in pathlib.Path("/home").glob("*"):
    if home_dir.is_dir():
        p = home_dir / ".local" / "share" / "Trash"
        if str(p) not in trash_dirs and p.exists():
            trash_dirs.append(str(p))
for d in trash_dirs:
    if d not in default_dirs:
        default_dirs.append(d)
trash_dirs = default_dirs

now = datetime.datetime.now()
for td in trash_dirs:
    td = pathlib.Path(td)
    files_dir = td / "files"
    info_dir = td / "info"
    if not files_dir.exists() and not info_dir.exists():
        continue
    # Scan every info/*.trashinfo file
    for trashinfo in info_dir.glob("*.trashinfo") if info_dir.exists() else []:
        config = configparser.ConfigParser()
        config.read([str(trashinfo)])
        # Parse [Trash Info] DeletionDate=YYYY-MM-DDTHH:MM:SS
        deletion_date_str = None
        if "[Trash Info]" in config:
            for key, value in config["[Trash Info]"].items():
                if key.strip() == "DeletionDate":
                    deletion_date_str = value.strip()
                    break
        if deletion_date_str is None:
            continue
        try:
            del_date = datetime.datetime.fromisoformat(deletion_date_str)
        except ValueError:
            continue
        age = now - del_date
        if age.days > RETENTION_DAYS:
            # Remove both info/<stem>.trashinfo and files/<stem>
            stem = trashinfo.stem
            # Remove info file
            try:
                trashinfo.unlink()
            except OSError:
                pass
            # Remove files file (never follow symlinks)
            fpath = files_dir / stem
            if fpath.exists():
                if fpath.is_symlink():
                    os.unlink(fpath)
                else:
                    fpath.unlink(missing_ok=True)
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

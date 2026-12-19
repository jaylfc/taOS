#!/usr/bin/env bash
# Syntax + key-behaviour tests for the recycle-bin install script.
#
# RED-FIRST coverage for the a2a-12139 fixes:
#   - shadow rm must FAIL CLOSED when trash-put fails (no rm -f fallback,
#     error reported, non-zero exit, file kept)
#   - retention sweep must age items by .trashinfo DeletionDate, not mtime
#     (a trashed file keeps its ORIGINAL mtime), fail closed on unparseable
#     dates, and only use mtime for true orphans (no .trashinfo)
#   - XDG_DATA_HOME=/var plus the /var/Trash -> /var/recycle-bin symlink so
#     trash-cli's $XDG_DATA_HOME/Trash resolves to the documented bin layout
#
# Run from the repo root: bash tests/test_recycle_bin_script.sh
set -euo pipefail
SCRIPT=app-catalog/_common/scripts/recycle-bin-install.sh

fail() { echo "FAIL: $1" >&2; exit 1; }
pass() { echo "PASS: $1"; }

TMPD=$(mktemp -d)
trap 'rm -rf "$TMPD"' EXIT

echo "test: bash -n syntax"
bash -n "$SCRIPT"

echo "test: shadow rm script contents are valid bash"
SHADOW=$(awk '/cat > \/usr\/local\/bin\/rm/,/^EOF$/' "$SCRIPT" | sed '1d;$d')
[ -n "$SHADOW" ] || fail "could not extract shadow rm script"
printf '%s\n' "$SHADOW" | bash -n

echo "test: sweep script contents are valid bash"
SWEEP=$(awk '/cat > \/usr\/local\/bin\/taos-recycle-sweep/,/^EOF$/' "$SCRIPT" | sed '1d;$d')
[ -n "$SWEEP" ] || fail "could not extract sweep script"
printf '%s\n' "$SWEEP" | bash -n

echo "test: service + timer unit files contain required sections/directives"
awk '/cat > \/etc\/systemd\/system\/tinyagentos-recycle-sweep.service/,/^EOF$/' "$SCRIPT" \
  | sed '1d;$d' > "$TMPD/tinyagentos-recycle-sweep.service"
awk '/cat > \/etc\/systemd\/system\/tinyagentos-recycle-sweep.timer/,/^EOF$/' "$SCRIPT" \
  | sed '1d;$d' > "$TMPD/tinyagentos-recycle-sweep.timer"
grep -q '^\[Unit\]' "$TMPD/tinyagentos-recycle-sweep.service" || fail "service missing [Unit]"
grep -q '^ExecStart=/usr/local/bin/taos-recycle-sweep$' "$TMPD/tinyagentos-recycle-sweep.service" \
  || fail "service ExecStart wrong"
grep -q '^\[Timer\]' "$TMPD/tinyagentos-recycle-sweep.timer" || fail "timer missing [Timer]"
grep -q '^OnUnitActiveSec=24h$' "$TMPD/tinyagentos-recycle-sweep.timer" || fail "timer not daily"
# Full systemd-analyze verify only where the ExecStart target actually exists:
# it validates command paths, and the sweep binary lives inside agent
# containers, not on dev hosts.
if [ -x /usr/local/bin/taos-recycle-sweep ] && command -v systemd-analyze >/dev/null 2>&1; then
  systemd-analyze verify "$TMPD"/tinyagentos-recycle-sweep.* || fail "systemd-analyze verify"
fi
pass "service + timer unit files structurally valid"

# ---------------------------------------------------------------------------
# Shadow rm: behaviour — fail closed when trash-put fails
# ---------------------------------------------------------------------------
printf '%s\n' "$SHADOW" > "$TMPD/rm-shadow"
chmod +x "$TMPD/rm-shadow"

mkdir -p "$TMPD/fakebin"
printf '#!/bin/sh\nexit 1\n' > "$TMPD/fakebin/trash-put"   # stub: trash-put FAILS
chmod +x "$TMPD/fakebin/trash-put"

echo "test: rm shadow fails closed when trash-put fails (file kept, error, non-zero exit)"
echo data > "$TMPD/target"
rc=0
TAOS_TRASH_DISABLE=0 PATH="$TMPD/fakebin:$PATH" bash "$TMPD/rm-shadow" "$TMPD/target" 2> "$TMPD/err" || rc=$?
[ "$rc" -ne 0 ] || fail "rm shadow exited 0 although trash-put failed (fail-open)"
[ -e "$TMPD/target" ] || fail "rm shadow deleted the file although trash-put failed (data loss)"
grep -qi "NOT deleted" "$TMPD/err" || fail "rm shadow did not report the failure on stderr"
pass "rm shadow fails closed: file kept, error reported, non-zero exit"

printf '#!/bin/sh\nexit 0\n' > "$TMPD/fakebin/trash-put"   # stub: trash-put SUCCEEDS
echo "test: rm shadow exits 0 when trash-put succeeds"
rc=0
TAOS_TRASH_DISABLE=0 PATH="$TMPD/fakebin:$PATH" bash "$TMPD/rm-shadow" "$TMPD/target" 2>/dev/null || rc=$?
[ "$rc" -eq 0 ] || fail "rm shadow exited non-zero when trash-put succeeded"
pass "rm shadow exits 0 when trash-put succeeds"

echo "test: no permanent-delete fallback in rm shadow"
printf '%s\n' "$SHADOW" | grep -q '|| /usr/bin/rm -f' \
  && fail "rm -f fallback still present in shadow rm script"
pass "no rm -f fallback in rm shadow"

# ---------------------------------------------------------------------------
# Sweep: behaviour — DeletionDate is the age source; mtime only for orphans
# ---------------------------------------------------------------------------
TMPBIN="$TMPD/bin"
mkdir -p "$TMPBIN/files" "$TMPBIN/info"
printf '%s\n' "$SWEEP" | sed "s|^BIN=/var/recycle-bin\$|BIN=$TMPBIN|" > "$TMPD/sweep"
chmod +x "$TMPD/sweep"

OLD_DATE=$(date -d '45 days ago' +%Y-%m-%dT%H:%M:%S)
RECENT_DATE=$(date -d '1 day ago' +%Y-%m-%dT%H:%M:%S)

mktrash() { # mktrash <name> <DeletionDate>
  printf '[Trash Info]\nPath=/home/user/%s\nDeletionDate=%s\n' "$1" "$2" > "$TMPBIN/info/$1.trashinfo"
  echo data > "$TMPBIN/files/$1"
}

mktrash old-item.txt "$OLD_DATE"            # expired            -> purge
mktrash recent-item.txt "$RECENT_DATE"      # within retention   -> keep
mktrash bad-date.txt "not-a-date"           # unparseable        -> keep (fail closed)
mktrash oldmtime-recent-deleted.txt "$RECENT_DATE"  # THE bug: old mtime, fresh deletion -> keep
touch -d '5 years ago' "$TMPBIN/files/oldmtime-recent-deleted.txt"
echo orphan > "$TMPBIN/files/orphan.txt"    # no metadata, old mtime -> purge
touch -d '45 days ago' "$TMPBIN/files/orphan.txt"
echo young-orphan > "$TMPBIN/files/young-orphan.txt"  # no metadata, fresh -> keep
printf '[Trash Info]\nPath=/gone\nDeletionDate=%s\n' "$OLD_DATE" \
  > "$TMPBIN/info/no-payload.txt.trashinfo" # expired, payload already gone -> metadata cleaned, exit 0

echo "test: sweep behaviour (DeletionDate authoritative, fail closed, orphans by mtime)"
rc=0
bash "$TMPD/sweep" 2> "$TMPD/sweep-err" || rc=$?
[ "$rc" -eq 0 ] || fail "sweep exited $rc (stderr: $(cat "$TMPD/sweep-err"))"
[ ! -e "$TMPBIN/files/old-item.txt" ] && [ ! -e "$TMPBIN/info/old-item.txt.trashinfo" ] \
  || fail "expired item not purged"
[ -e "$TMPBIN/files/recent-item.txt" ] && [ -e "$TMPBIN/info/recent-item.txt.trashinfo" ] \
  || fail "recent item purged (DeletionDate ignored?)"
[ -e "$TMPBIN/files/bad-date.txt" ] && [ -e "$TMPBIN/info/bad-date.txt.trashinfo" ] \
  || fail "unparseable DeletionDate purged (not fail-closed)"
[ -e "$TMPBIN/files/oldmtime-recent-deleted.txt" ] \
  || fail "item with old mtime but FRESH DeletionDate was purged (the original mtime bug)"
[ ! -e "$TMPBIN/files/orphan.txt" ] || fail "orphan (no .trashinfo, old mtime) not purged"
[ -e "$TMPBIN/files/young-orphan.txt" ] || fail "young orphan purged"
[ ! -e "$TMPBIN/info/no-payload.txt.trashinfo" ] \
  || fail "expired metadata without payload not cleaned"
pass "sweep: DeletionDate authoritative, unparseable kept, orphans by mtime, payload-before-metadata"

# ---------------------------------------------------------------------------
# Static wiring checks
# ---------------------------------------------------------------------------
echo "test: XDG wiring — XDG_DATA_HOME=/var + /var/Trash symlink to the bin"
grep -qx 'export XDG_DATA_HOME=/var' "$SCRIPT" \
  || fail "profile.d must export XDG_DATA_HOME=/var (trash-cli resolves \$XDG_DATA_HOME/Trash)"
grep -q 'ln -sfn /var/recycle-bin /var/Trash' "$SCRIPT" \
  || fail "missing /var/Trash -> /var/recycle-bin symlink (trash root must BE the documented bin)"
pass "XDG wiring present"

echo "test: chmod is conditional on filesystem size"
grep -q 'df -B1' "$SCRIPT" || fail "chmod 1777/775 conditional on df -B1 missing"
pass "chmod is conditional (checks disk size)"

echo "all tests passed"
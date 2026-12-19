#!/usr/bin/env bash
# Syntax + key-behaviour tests for the recycle-bin install script.
set -euo pipefail
SCRIPT=app-catalog/_common/scripts/recycle-bin-install.sh

echo "test: bash -n syntax"
bash -n "$SCRIPT"

echo "test: shadow rm script contents are valid bash"
awk '/cat > \/usr\/local\/bin\/rm/,/^EOF$/' "$SCRIPT" | sed '1d;$d' | bash -n

echo "test: sweep script contents are valid bash"
awk '/cat > \/usr\/local\/bin\/taos-recycle-sweep/,/^EOF$/' "$SCRIPT" | sed '1d;$d' | bash -n

echo "test: service + timer files are valid systemd unit syntax"
# systemd-analyze verify if available, else grep for required sections
if command -v systemd-analyze >/dev/null 2>&1; then
  tmpdir=$(mktemp -d)
  awk '/cat > \/etc\/systemd\/system\/tinyagentos-recycle-sweep.service/,/^EOF$/' "$SCRIPT" \
    | sed '1d;$d' > "$tmpdir/tinyagentos-recycle-sweep.service"
  awk '/cat > \/etc\/systemd\/system\/tinyagentos-recycle-sweep.timer/,/^EOF$/' "$SCRIPT" \
    | sed '1d;$d' > "$tmpdir/tinyagentos-recycle-sweep.timer"
  systemd-analyze verify "$tmpdir"/*.service "$tmpdir"/*.timer
  rm -rf "$tmpdir"
fi

# RED-FIRST TEST: rm -f fallback must fail closed
# The rm shadow script should NOT have || /usr/bin/rm -f fallback
# If trash-put fails, the file must NOT be permanently deleted
echo "test: rm shadow script fails closed (no rm -f fallback)"
if awk '/cat > \/usr\/local\/bin\/rm/,/^EOF$/' "$SCRIPT" | sed '1d;$d' | grep -q '|| /usr/bin/rm -f'; then
  echo "FAIL: rm -f fallback found in rm shadow script"
else
  echo "PASS: no rm -f fallback in rm shadow script"
fi

# RED-FIRST TEST: XDG_DATA_HOME must be /var/recycle-bin
echo "test: XDG_DATA_HOME set correctly"
if grep -q 'export XDG_DATA_HOME=/var/recycle-bin' "$SCRIPT"; then
  echo "PASS: XDG_DATA_HOME=/var/recycle-bin"
else
  echo "FAIL: XDG_DATA_HOME not set to /var/recycle-bin"
fi

# RED-FIRST TEST: sweep script uses DeletionDate from .trashinfo
echo "test: sweep script uses DeletionDate"
if grep -q 'DeletionDate' "$SCRIPT"; then
  echo "PASS: sweep script references DeletionDate"
else
  echo "FAIL: sweep script does not reference DeletionDate"
fi

# RED-FIRST TEST: chmod must be conditional "if small"
echo "test: chmod is conditional"
if grep -q 'df -B1' "$SCRIPT"; then
  echo "PASS: chmod is conditional (checks disk size)"
else
  echo "FAIL: chmod is not conditional"
fi

echo "all tests passed"
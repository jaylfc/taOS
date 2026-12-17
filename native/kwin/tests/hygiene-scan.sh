#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# hygiene-scan.sh DIR: fail on compiled binaries, backups, caches, and private data under DIR.
set -u
dir=${1:?usage: hygiene-scan.sh DIR}
bad=0
while IFS= read -r -d '' f; do
    case $f in
        */manifest/host-listing.tsv|*/tests/hygiene-scan.sh|*/tests/test_repo_hygiene.sh) continue ;;
    esac
    case $f in
        *.bak|*.bak-*|*.orig|*.rej|*~|*/__pycache__/*|*.pyc|*.o|*.so|*.a) echo "backup or build output: $f"; bad=1; continue ;;
    esac
    if [ "$(head -c 4 "$f" | od -An -c | tr -d ' ')" = '177ELF' ]; then echo "compiled binary: $f"; bad=1; continue; fi
    grep -Iq . "$f" 2>/dev/null || continue
    if grep -nE '/home/[A-Za-z0-9_.-]+|/Users/[A-Za-z0-9_.-]+' "$f" >/dev/null; then echo "home path in $f"; bad=1; fi
    if grep -nE '(^|[^0-9.])([0-9]{1,3}\.){3}[0-9]{1,3}([^0-9.]|$)' "$f" | grep -vE '^[0-9]+:.*(0\.0\.0\.0|127\.0\.0\.1)' >/dev/null; then echo "address in $f"; bad=1; fi
    if grep -niE 'taosdesktop|tailscale|\.ts\.net|jaylfc|[^a-z]jay[^a-z]' "$f" >/dev/null; then echo "private name in $f"; bad=1; fi
    if grep -n "$(printf '\342\200\224')" "$f" >/dev/null; then echo "em dash in $f"; bad=1; fi
done < <(find "$dir" -type f -print0)
exit "$bad"

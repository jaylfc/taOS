#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Manifest test: installing native/kwin into an empty root gives the file list and hashes of the
# hand-placed /opt/taos/kwin that was read from the first host (manifest/host-listing.tsv), minus the
# written list of deliberate differences (manifest/deliberate-differences.tsv).
set -u
. "$(dirname "$0")/lib.sh"

LISTING=$KWIN_DIR/manifest/host-listing.tsv
DIFFS=$KWIN_DIR/manifest/deliberate-differences.tsv
TAB=$(printf '\t')

# installed_listing ROOT: the same TSV shape as the host listing, for ROOT/opt/taos/kwin.
installed_listing() {
    local base=$1/opt/taos/kwin p
    [ -d "$base" ] || return 1
    (cd "$base" && find . ! -type d -print0 | sort -z | while IFS= read -r -d '' p; do
        p=${p#./}
        if [ -L "$p" ]; then
            printf 'l\t-\t-\t%s\t%s\n' "$p" "$(readlink "$p")"
        else
            printf 'f\t%s\t%s\t%s\t-\n' "$(stat -c %a "$p")" "$(sha256sum "$p" | cut -d' ' -f1)" "$p"
        fi
    done)
}

# expected_listing INSTALLED: the host listing with the deliberate differences applied.
#   omitted  host path that the repo does not install
#   built    host path produced by a build recipe, never committed or installed by install.sh
#   changed  installed, content differs on purpose (the new line is read from the installed tree)
#   link     host regular file installed as a symlink (the new line is read from the installed tree)
#   added    installed, not on the host
expected_listing() {
    local installed=$1
    awk -F'\t' -v OFS='\t' '
        FILENAME == ARGV[1] { if ($1 !~ /^#/ && NF >= 2) kind[$1] = $2; next }
        FILENAME == ARGV[2] { inst[$4] = $0; next }
        {
            k = kind[$4]
            if (k == "omitted" || k == "built") next
            if ((k == "changed" || k == "link") && ($4 in inst)) { print inst[$4]; next }
            print
        }
        END { for (p in kind) if (kind[p] == "added" && (p in inst)) print inst[p] }
    ' "$DIFFS" "$installed" "$LISTING" | sort -t"$TAB" -k4,4
}

install_matches_host_listing() {
    local root; root=$(scratch)
    "$KWIN_DIR/install.sh" --destdir "$root" >/dev/null || { echo "install.sh failed or missing"; return 1; }
    installed_listing "$root" | sort -t"$TAB" -k4,4 >"$root/installed.tsv"
    expected_listing "$root/installed.tsv" >"$root/expected.tsv"
    if ! diff -u "$root/expected.tsv" "$root/installed.tsv" >"$root/diff.txt"; then
        head -n 40 "$root/diff.txt"; rm -rf "$root"; return 1
    fi
    rm -rf "$root"
}

differences_are_honest() {
    # Every deliberate difference names a path, a known kind and a reason; omitted and built paths
    # are really on the host listing; "changed" paths really differ from the host hash.
    local root; root=$(scratch)
    "$KWIN_DIR/install.sh" --destdir "$root" >/dev/null || { echo "install.sh failed or missing"; return 1; }
    installed_listing "$root" >"$root/installed.tsv"
    awk -F'\t' '
        FILENAME == ARGV[1] { host[$4] = $3; next }
        FILENAME == ARGV[2] { inst[$4] = $3; instkind[$4] = $1; next }
        /^#/ || NF == 0 { next }
        {
            p = $1; k = $2
            if (NF < 3 || $3 == "") { print "no reason for " p; bad = 1; next }
            if (k != "omitted" && k != "built" && k != "changed" && k != "link" && k != "added") { print "unknown kind " k " for " p; bad = 1; next }
            if ((k == "omitted" || k == "built" || k == "changed" || k == "link") && !(p in host)) { print p " is not on the host listing"; bad = 1 }
            if ((k == "omitted" || k == "built") && (p in inst)) { print p " is " k " but the install produces it"; bad = 1 }
            if ((k == "changed" || k == "link" || k == "added") && !(p in inst)) { print p " is " k " but the install does not produce it"; bad = 1 }
            if (k == "changed" && (p in host) && (p in inst) && host[p] == inst[p]) { print p " is listed changed but matches the host hash"; bad = 1 }
            if (k == "link" && instkind[p] != "l") { print p " is listed link but is not a symlink"; bad = 1 }
            if (k == "added" && (p in host)) { print p " is listed added but is on the host"; bad = 1 }
        }
        END { exit bad }
    ' "$LISTING" "$root/installed.tsv" "$DIFFS"
    local rc=$?
    rm -rf "$root"
    return $rc
}

modes_match_host() {
    local root; root=$(scratch)
    "$KWIN_DIR/install.sh" --destdir "$root" >/dev/null || { echo "install.sh failed or missing"; return 1; }
    local kind mode sha path bad=0
    while IFS=$'\t' read -r kind mode sha path _; do
        [ "$kind" = f ] || continue
        [ -f "$root/opt/taos/kwin/$path" ] && [ ! -L "$root/opt/taos/kwin/$path" ] || continue
        [ "$(stat -c %a "$root/opt/taos/kwin/$path")" = "$mode" ] || { echo "mode of $path differs from host $mode"; bad=1; }
    done <"$LISTING"
    rm -rf "$root"
    return $bad
}

check install_matches_host_listing install_matches_host_listing
check differences_are_honest differences_are_honest
check modes_match_host modes_match_host
finish

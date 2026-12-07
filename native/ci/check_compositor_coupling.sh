#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Compositor coupling gate: no sway/KWin-specific code outside the allowed
# compositor/adapter boundaries.
#
# Scans tracked non-markdown code files for case-sensitive, bounded patterns:
#   \bswaymsg\b  SWAYSOCK  \bi3ipc\b  sway-ipc  org.kde.KWin
#   \bkwin_wayland\b  \bkscreen-doctor\b  zkde_  org_kde_  zwlr_
# (word-bounded, so QQuickWindow is never a hit).
#
# Coupling is allowed by design inside the boundary:
#   native/kwin/            native/testing/kwin-harness/
#   native/shell/window/    native/shell/display/    native/input/    distro/
# Markdown files are scanned and reported for info only; they never fail.
#
# A file fails when it has more hits than its entry in
# compositor-coupling-baseline.json, or when a previously clean non-allowed
# file gains hits (a new file has a baseline of 0). The baseline may only
# shrink; run with --update to rewrite it from the tree. Never raise a
# baseline to get a PR through: move the coupling into an allowed boundary
# or remove it.
#
#   native/ci/check_compositor_coupling.sh        check
#   native/ci/check_compositor_coupling.sh --update  rewrite the baseline
set -eu

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${CC_ROOT:-$(cd "$HERE/../.." && pwd)}"
BASELINE="$ROOT/native/ci/compositor-coupling-baseline.json"

PATTERN='\bswaymsg\b|SWAYSOCK|\bi3ipc\b|sway-ipc|org\.kde\.KWin|\bkwin_wayland\b|\bkscreen-doctor\b|zkde_|org_kde_|zwlr_'

ALLOW_DIRS=(native/kwin/ native/testing/kwin-harness/ native/shell/window/ native/shell/display/ native/input/ distro/)

is_allowed() {
    local rel="$1" d
    for d in "${ALLOW_DIRS[@]}"; do
        [[ "$rel" == "$d"* ]] && return 0
    done
    return 1
}

count_hits() {
    local n
    n=$(grep -oE "$PATTERN" "$1" 2>/dev/null | wc -l)
    n=${n//[[:space:]]/}
    echo "${n:-0}"
}

update=0
[[ "${1:-}" == "--update" ]] && update=1

# baseline: relpath -> hit count
declare -A base=()
if [[ -f "$BASELINE" ]]; then
    while IFS=$'\t' read -r rel cnt; do
        [[ -n "$rel" ]] && base["$rel"]="$cnt"
    done < <(python3 - "$BASELINE" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
for k in sorted(d):
    print(k + "\t" + str(d[k]))
PY
    )
fi

# scan tracked non-markdown, non-allowed files
declare -A counts=()
md_lines=()
mapfile -t tracked < <(git -C "$ROOT" ls-files)
for rel in "${tracked[@]}"; do
    [[ -n "$rel" ]] || continue
    if [[ "$rel" == *.md ]]; then
        c=$(count_hits "$ROOT/$rel")
        [[ "$c" -gt 0 ]] && md_lines+=("$rel:$c")
        continue
    fi
    is_allowed "$rel" && continue
    c=$(count_hits "$ROOT/$rel")
    [[ "$c" -gt 0 ]] && counts["$rel"]="$c"
done

if [[ $update -eq 1 ]]; then
    tmpf="$(mktemp)"
    for rel in $(printf '%s\n' "${!counts[@]}" | sort); do
        printf '%s\t%s\n' "$rel" "${counts[$rel]}" >> "$tmpf"
    done
    python3 - "$BASELINE" "$tmpf" <<'PY'
import json, sys
base_path, tsv_path = sys.argv[1], sys.argv[2]
counts = {}
with open(tsv_path, encoding="utf-8") as fh:
    for line in fh:
        line = line.rstrip("\n")
        if not line:
            continue
        rel, cnt = line.rsplit("\t", 1)
        counts[rel] = int(cnt)
with open(base_path, "w", encoding="utf-8") as fh:
    json.dump(counts, fh, indent=1, sort_keys=True)
    fh.write("\n")
print("baseline written: %d hit(s) in %d file(s)" % (sum(counts.values()), len(counts)))
PY
    rm -f "$tmpf"
    exit 0
fi

bad=()
improved=()
total=0
for rel in "${!counts[@]}"; do
    c=${counts[$rel]}
    total=$((total + c))
    b=${base[$rel]:-0}
    if [[ "$c" -gt "$b" ]]; then
        bad+=("$rel")
    fi
done
for rel in "${!base[@]}"; do
    c=${counts[$rel]:-0}
    if [[ "$c" -lt "${base[$rel]}" ]]; then
        improved+=("$rel")
    fi
done

echo "compositor-coupling: $total hit(s) in ${#counts[@]} non-allowed file(s) (baseline ${#base[@]} file(s))"
if [[ ${#md_lines[@]} -gt 0 ]]; then
    for line in "${md_lines[@]}"; do
        echo "  info (markdown): $line"
    done
fi
if [[ ${#improved[@]} -gt 0 ]]; then
    for rel in "${improved[@]}"; do
        echo "  note: $rel improved (${base[$rel]} -> ${counts[$rel]:-0}); run native/ci/check_compositor_coupling.sh --update to lock it in"
    done
fi

if [[ ${#bad[@]} -gt 0 ]]; then
    echo
    echo "FAIL: new or increased compositor coupling outside the allowed boundary."
    for rel in "${bad[@]}"; do
        echo "  $rel: ${counts[$rel]} now, baseline ${base[$rel]:-0}"
    done
    echo "  Move the coupling into an allowed boundary (native/kwin/,"
    echo "  native/testing/kwin-harness/, native/shell/window/, native/shell/display/,"
    echo "  native/input/, distro/) or remove it."
    echo "  To lock in a fix, lower the baseline with native/ci/check_compositor_coupling.sh --update"
    exit 1
fi
exit 0

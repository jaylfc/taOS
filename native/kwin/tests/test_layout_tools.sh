#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Every tool that taos-display-wake and power/taos_power/*.py look for beside
# themselves (session/ or bin/) has a row in layout.tsv, so the installer puts it
# next to them. The names are read from the code, not hardcoded: the list must be
# non-empty AND must contain taos-display-attached, so an extraction that finds
# nothing cannot pass. RED until session/taos-display-attached has a layout row.
set -u
. "$(dirname "$0")/lib.sh"

LAYOUT=$KWIN_DIR/layout.tsv
WAKE=$KWIN_DIR/session/taos-display-wake
POWER=$KWIN_DIR/power/taos_power

# sibling_tool_names: the taos-<name> tools these two sources look for beside
# themselves.
#   session/taos-display-wake builds one as "$(dirname ...)/taos-NAME"
#   power/taos_power/*.py builds one as os.path.join(folder, "taos-NAME")
# (a PATH lookup such as `exec taos-kwin-display` is not a beside-yourself lookup
# and is not collected; `os.path.join(base, "taos", ...)` has no hyphenated name.)
sibling_tool_names() {
    {
        grep -oE '\)/taos-[a-z0-9-]+' "$WAKE" 2>/dev/null | sed 's|^)/||'
        grep -hoE 'os\.path\.join\([a-z_]+, "taos-[a-z0-9-]+"' "$POWER"/*.py 2>/dev/null \
            | grep -oE 'taos-[a-z0-9-]+'
    } | sort -u
}

# layout_has_tool TOOL: true when layout.tsv has a row whose repo path or install
# path ends with TOOL (the tool is installed under some name).
layout_has_tool() {
    local tool=$1
    awk -F'\t' -v t="$tool" '
        $1 !~ /^#/ && NF >= 4 {
            repo = $3; inst = $4
            sub(/.*\//, "", repo); sub(/.*\//, "", inst)
            if (repo == t || inst == t) found = 1
        }
        END { exit !found }
    ' "$LAYOUT"
}

every_sibling_tool_is_installed() {
    local names t missing=0
    names=$(sibling_tool_names)
    if [ -z "$names" ]; then
        echo "no beside-yourself tools found in taos-display-wake or power/taos_power"
        return 1
    fi
    if ! printf '%s\n' "$names" | grep -qx 'taos-display-attached'; then
        echo "taos-display-attached was not found in the code; the extraction is wrong"
        return 1
    fi
    while IFS= read -r t; do
        [ -n "$t" ] || continue
        if ! layout_has_tool "$t"; then
            echo "$t has no row in layout.tsv"
            missing=1
        fi
    done <<<"$names"
    return $missing
}

check every_sibling_tool_is_installed every_sibling_tool_is_installed
finish

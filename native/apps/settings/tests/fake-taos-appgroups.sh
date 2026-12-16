#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Fake taos-appgroups for the Graphics cards & memory tests: records every argv line in $FAKE_APPGROUPS_LOG,
# lists two groups, and answers `placement set` as the verb named by tsk-qtstvp would, unless
# FAKE_APPGROUPS_NO_PLACEMENT is set (then it fails as today's CLI does: a usage error, exit 2).
[ -n "$FAKE_APPGROUPS_LOG" ] && printf '%s\n' "$*" >> "$FAKE_APPGROUPS_LOG"
case "$1" in
  groups)
    printf '%s\n' '{"event":"done","ok":true,"groups":[{"name":"user-apps","display_name":"My apps","state":"running","apps":["firefox"]},{"name":"studio","display_name":"Studio","state":"stopped","apps":[]}]}'
    exit 0 ;;
  placement)
    if [ -n "$FAKE_APPGROUPS_NO_PLACEMENT" ]; then
      printf '%s\n' 'usage: taos-appgroups ensure-default | groups | ...' >&2
      exit 2
    fi
    printf '%s\n' '{"event":"done","ok":true}'
    exit 0 ;;
esac
exit 2

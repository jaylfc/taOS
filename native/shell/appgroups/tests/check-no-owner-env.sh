#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# check-no-owner-env.sh PROGRAM [FORBIDDEN KNOWN]
# A shipped program must not contain the variable with which a test chooses the confirmation socket. KNOWN is a name
# that is in the program: when it is not found either, the search itself does not work, and that is a failure too.
set -u
bin=$1; forbidden=${2:-TAOS_APPGROUPS_OWNER_DIR}; known=${3:-TAOS_APPGROUPS_DATA}
LC_ALL=C grep -a -F -q "$known" "$bin" || { echo "$known not found in $bin: this check cannot see" >&2; exit 1; }
if LC_ALL=C grep -a -F -q "$forbidden" "$bin"; then
    echo "$forbidden is compiled into $bin" >&2
    exit 1
fi
exit 0

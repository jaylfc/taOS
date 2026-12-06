#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# A stand-in for the Blender bridge server (a separate program taOS never ships): it just stays up until stopped.
[ -n "${FAKE_BRIDGE_STARTED:-}" ] && echo started > "$FAKE_BRIDGE_STARTED"
while true; do sleep 1; done

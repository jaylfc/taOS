#!/bin/bash
# tinyagentos uninstaller for the taOS image-edit service (#4491)
# ---------------------------------------------------------------------------
# Stops and removes the "taos-image-edit" container, so a Store uninstall
# does not leave the service running with its port published. The model
# volume is KEPT on purpose: it holds ~208 MB of downloaded LaMa weights,
# and removing a user's data is a separate, explicit decision.
# ---------------------------------------------------------------------------
set -uo pipefail

IMAGE_EDIT_CONTAINER="${TAOS_IMAGE_EDIT_CONTAINER:-taos-image-edit}"

log() { echo -e "\033[1;34m[image-edit]\033[0m $*"; }

if docker container inspect "$IMAGE_EDIT_CONTAINER" >/dev/null 2>&1; then
    docker rm -f "$IMAGE_EDIT_CONTAINER" >/dev/null 2>&1 || true
    log "image-edit container $IMAGE_EDIT_CONTAINER removed"
else
    log "image-edit container $IMAGE_EDIT_CONTAINER not present; nothing to remove"
fi
log "image-edit uninstalled (model volume kept)"

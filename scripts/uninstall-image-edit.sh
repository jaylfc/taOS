#!/bin/bash
# tinyagentos uninstaller for the taOS image-edit service (#4491)
# ---------------------------------------------------------------------------
# Stops and removes the "taos-image-edit" container, so a Store uninstall
# does not leave the service running with its port published. The model
# volume is KEPT on purpose: it holds ~208 MB of downloaded LaMa weights,
# and removing a user's data is a separate, explicit decision.
#
# Exit status is honest: a container that cannot be removed, or a docker
# that does not answer at all, fails the uninstall so the Store can warn —
# only a container that is genuinely absent is a quiet success.
# ---------------------------------------------------------------------------
set -uo pipefail

IMAGE_EDIT_CONTAINER="${TAOS_IMAGE_EDIT_CONTAINER:-taos-image-edit}"

log() { echo -e "\033[1;34m[image-edit]\033[0m $*"; }
warn() { echo -e "\033[1;31m[image-edit]\033[0m $*" >&2; }

if docker container inspect "$IMAGE_EDIT_CONTAINER" >/dev/null 2>&1; then
    if docker rm -f "$IMAGE_EDIT_CONTAINER" >/dev/null; then
        log "image-edit container $IMAGE_EDIT_CONTAINER removed"
    else
        warn "image-edit container $IMAGE_EDIT_CONTAINER could not be removed"
        exit 1
    fi
elif ! _listing="$(docker container ls -a --format "{{.Names}}" 2>/dev/null)"; then
    warn "docker did not answer the container listing; cannot tell whether $IMAGE_EDIT_CONTAINER exists"
    exit 1
elif printf '%s\n' "$_listing" | grep -qxF -- "$IMAGE_EDIT_CONTAINER"; then
    warn "image-edit container $IMAGE_EDIT_CONTAINER exists but could not be inspected"
    exit 1
elif docker version >/dev/null 2>&1; then
    log "image-edit container $IMAGE_EDIT_CONTAINER not present; nothing to remove"
else
    warn "docker is not answering; cannot tell whether $IMAGE_EDIT_CONTAINER exists"
    exit 1
fi
log "image-edit uninstalled (model volume kept)"

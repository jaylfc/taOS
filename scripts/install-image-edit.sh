#!/bin/bash
# tinyagentos installer for the taOS image-edit service (#4491)
# ---------------------------------------------------------------------------
# The taOS-owned image-editing backend (services/image-edit): LaMa erase on
# ONNX Runtime, replacing the archived IOPaint as the fast CPU tier. Built
# and installed into its own container, versioned with taOS.
#
# The image is built from this checkout's services/image-edit directory and
# run as the container "taos-image-edit". The service has NO login, so the
# container's port is published on the host's loopback only (127.0.0.1) —
# the same posture as the flux-fill backend. Inside the container the
# service binds 0.0.0.0 under TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK=1 (set in
# the Dockerfile): the network boundary is the host's loopback.
#
# The port is the service's own default, 30910 — inside the 30000-32767
# range set for this service in part 1 of #4491. (The port allocator's hash
# slot for app_id "image-edit" is 39830, outside that range; the service
# refuses ports outside it, so the manifest pins 30910.)
#
# The LaMa weights (~208 MB) download on the first erase into the named
# volume taos-image-edit-models, so they survive container replacement.
# ---------------------------------------------------------------------------
set -euo pipefail

IMAGE_EDIT_VERSION="0.2.0"
IMAGE_EDIT_IMAGE="${TAOS_IMAGE_EDIT_IMAGE:-taos-image-edit:${IMAGE_EDIT_VERSION}}"
IMAGE_EDIT_CONTAINER="${TAOS_IMAGE_EDIT_CONTAINER:-taos-image-edit}"
IMAGE_EDIT_PORT="${TAOS_IMAGE_EDIT_PORT:-30910}"
IMAGE_EDIT_BIND="${TAOS_IMAGE_EDIT_BIND:-127.0.0.1}"
IMAGE_EDIT_VOLUME="${TAOS_IMAGE_EDIT_VOLUME:-taos-image-edit-models}"
IMAGE_EDIT_HEALTH_TIMEOUT="${TAOS_IMAGE_EDIT_HEALTH_TIMEOUT:-60}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_DIR="$SCRIPT_DIR/../services/image-edit"

log() { echo -e "\033[1;34m[image-edit]\033[0m $*"; }
die() { echo -e "\033[1;31m[image-edit]\033[0m $*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || die "docker not found — the image-edit service installs into its own container"
[ -f "$SERVICE_DIR/Dockerfile" ] || die "service sources not found at $SERVICE_DIR"

# Idempotent: the right image already running under the right name WITH
# the requested configuration is done. A changed port, bind or volume is
# not "already installed" — the container is recreated below, so what the
# script reports is what is actually published.
_bindings() { docker inspect -f '{{range $p, $v := .HostConfig.PortBindings}}{{range $v}}{{.HostIp}}:{{.HostPort}} {{end}}{{end}}' "$IMAGE_EDIT_CONTAINER" 2>/dev/null || true; }
_mounts() { docker inspect -f '{{range .Mounts}}{{.Name}}:{{.Destination}} {{end}}' "$IMAGE_EDIT_CONTAINER" 2>/dev/null || true; }
if [ "$(docker inspect -f '{{.State.Running}}' "$IMAGE_EDIT_CONTAINER" 2>/dev/null || true)" = "true" ] \
   && [ "$(docker inspect -f '{{.Config.Image}}' "$IMAGE_EDIT_CONTAINER" 2>/dev/null || true)" = "$IMAGE_EDIT_IMAGE" ] \
   && [ "$(echo $(_bindings))" = "$IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT" ] \
   && case " $(_mounts) " in *" $IMAGE_EDIT_VOLUME:/models "*) true ;; *) false ;; esac \
   && docker image inspect "$IMAGE_EDIT_IMAGE" >/dev/null 2>&1; then
    log "image-edit already installed and running: $IMAGE_EDIT_IMAGE on $IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT"
    exit 0
fi

log "building $IMAGE_EDIT_IMAGE from $SERVICE_DIR"
docker build -t "$IMAGE_EDIT_IMAGE" "$SERVICE_DIR" || die "docker build failed"

# Keep the working container recoverable until the replacement is
# healthy: it is renamed aside, and put back if the new one cannot
# serve — including when this script is interrupted anywhere between
# the rename and the health check passing.
IMAGE_EDIT_PREVIOUS="${IMAGE_EDIT_CONTAINER}-previous"
_previous_set_aside=""
_replacement_started=""
# Put the set-aside container back under its real name and start it.
# Used when the replacement cannot serve: a failed `docker run`, a
# container that starts but never answers /health, or an interrupted
# install. Idempotent: once the previous container is back under its
# real name (or was never set aside), later calls do nothing.
restore_previous() {
    if [ -n "$_previous_set_aside" ]; then
        if docker container inspect "$IMAGE_EDIT_PREVIOUS" >/dev/null 2>&1; then
            docker rm -f "$IMAGE_EDIT_CONTAINER" >/dev/null 2>&1 || true
            docker rename "$IMAGE_EDIT_PREVIOUS" "$IMAGE_EDIT_CONTAINER" || true
            docker start "$IMAGE_EDIT_CONTAINER" >/dev/null || true
        fi
    elif [ -n "$_replacement_started" ]; then
        docker rm -f "$IMAGE_EDIT_CONTAINER" >/dev/null 2>&1 || true
    fi
}
# What a rollback achieved, said honestly: a previous container exists
# to restore only when one was set aside; on a first install the rollback
# just removes the failed container, and the messages must not claim
# otherwise.
_rollback_note() {
    if [ -n "$_previous_set_aside" ]; then
        echo "the previous container was restored"
    else
        echo "the failed container was removed"
    fi
}
# From the rename until the new container answers /health, ANY exit —
# Ctrl-C, SIGTERM, or a failing command under `set -e` — must restore
# the previous container rather than leave the old service renamed
# aside and stopped (the next run would remove it for good). The trap
# is cleared once the new container is healthy.
_restore_on_exit() {
    trap - INT TERM EXIT
    restore_previous
    exit 1
}
trap _restore_on_exit INT TERM EXIT

docker rm -f "$IMAGE_EDIT_PREVIOUS" >/dev/null 2>&1 || true
if docker container inspect "$IMAGE_EDIT_CONTAINER" >/dev/null 2>&1; then
    docker rename "$IMAGE_EDIT_CONTAINER" "$IMAGE_EDIT_PREVIOUS" || die "could not set the existing container aside"
    _previous_set_aside="yes"
    # A renamed container keeps running and holding its published port;
    # stop it so a same-port replacement can bind. The restore path
    # starts it again.
    docker stop "$IMAGE_EDIT_PREVIOUS" >/dev/null 2>&1 || true
else
    # inspect failed: that alone does not prove the container is absent.
    # If it does exist, nothing is set aside, `docker run` would fail on
    # the taken name, and the rollback (with _replacement_started set)
    # would then remove the working container. Check the listing first,
    # the same check the uninstaller makes: only a name that is not
    # listed is free, so only then may the install go on.
    if ! _existing_names="$(docker ps -a --format '{{.Names}}' 2>/dev/null)"; then
        die "could not list containers to check whether $IMAGE_EDIT_CONTAINER exists — nothing changed"
    fi
    if printf '%s\n' "$_existing_names" | grep -qxF -- "$IMAGE_EDIT_CONTAINER"; then
        die "$IMAGE_EDIT_CONTAINER exists but could not be read, nothing changed"
    fi
fi

log "starting container $IMAGE_EDIT_CONTAINER on $IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT (loopback only)"
# The attempt is under way from here, not from docker run's success: if
# the daemon creates the container but cannot start it — or this script
# is interrupted while docker run is busy — the rollback must still
# remove the new container.
_replacement_started="yes"
if ! docker run -d \
    --name "$IMAGE_EDIT_CONTAINER" \
    --restart unless-stopped \
    -p "$IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT:30910" \
    -v "$IMAGE_EDIT_VOLUME:/models" \
    "$IMAGE_EDIT_IMAGE" >/dev/null; then
    log "the new container failed to start; rolling back"
    restore_previous
    die "docker run failed — $(_rollback_note)"
fi

# `docker run` returning only proves the container started, not that the
# service inside it is up: it may exit or crash-loop immediately. Keep the
# previous container until the new one answers /health on the published
# port; only then is the install a success worth dropping it for.
log "waiting up to ${IMAGE_EDIT_HEALTH_TIMEOUT}s for http://$IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT/health"
healthy=""
_health_deadline=$((SECONDS + IMAGE_EDIT_HEALTH_TIMEOUT))
while [ "$SECONDS" -lt "$_health_deadline" ]; do
    if curl -fsS --max-time 3 "http://$IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT/health" >/dev/null 2>&1; then
        healthy="yes"
        break
    fi
    sleep 1
done
if [ -z "$healthy" ]; then
    log "the new container did not answer /health; rolling back"
    restore_previous
    die "the new container did not answer /health — $(_rollback_note)"
fi
# The new container is healthy: the previous one is no longer a
# fallback, so the restore trap comes off before it is dropped.
trap - INT TERM EXIT
docker rm -f "$IMAGE_EDIT_PREVIOUS" >/dev/null 2>&1 || true

log "image-edit installed: container $IMAGE_EDIT_CONTAINER, http://$IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT"
log "health: curl http://$IMAGE_EDIT_BIND:$IMAGE_EDIT_PORT/health"

#!/usr/bin/env bash
# taOS first-boot script.
#
# Runs once after the Debian 13 base install, on the first boot of the taOS netinst ISO:
#   1. installs the taOS controller with the maintained scripts/install-server.sh at
#      EXACTLY the commit the native bundle was built from (read from native-latest's
#      manifest.tsv), so controller + desktop are always in lockstep (lead msg 10059);
#   2. downloads the native desktop bundle (the rolling `native-latest` prerelease asset
#      taos-native-<version>-amd64.tar.zst), verifies its sha256, and extracts it into /;
#   3. runs the post-install steps and sets the desktop session to KWin from Debian 13
#      (the preseed installs kwin-wayland and the minimal KDE session pieces, no full KDE).
#
# Logs to /var/log/taos-firstboot.log. On failure it leaves a clear message on the console
# (/dev/console and /run/endboot) and exits non-zero WITHOUT writing the done marker, so the
# taos-firstboot.service oneshot retries on the next boot (ConditionPathExists=!.../firstboot.done).
#
# Network install only: nothing secret, no hostname, no IP, no account is baked in; the bundle
# URL and the controller release are resolved at runtime from the public taOS releases.

set -euo pipefail

# Allow test override of root paths via TAOS_FIRSTBOOT_ROOT
TAOS_ROOT="${TAOS_FIRSTBOOT_ROOT:-/}"
LOG_FILE="${TAOS_ROOT}/var/log/taos-firstboot.log"
DONE_FILE="${TAOS_ROOT}/var/lib/taos/firstboot.done"
SYSTEMCTL_CMD="systemctl"

# The public taOS releases (network install only; override for testing)
TAOS_REPO="${TAOS_REPO:-jaylfc/taOS}"
GH_API="${GH_API:-https://api.github.com}"
# The native desktop bundle is published to the rolling `native-latest` prerelease
BUNDLE_TAG="${TAOS_BUNDLE_TAG:-native-latest}"
BUNDLE_GLOB="${TAOS_BUNDLE_GLOB:-taos-native-*-amd64.tar.zst}"
# The controller is installed with the maintained scripts/install-server.sh at EXACTLY
# the commit the native bundle was built from (lead msg 10059): first boot downloads
# native-latest's manifest.tsv first, reads its `# git_sha`, and installs the controller
# at that commit, so the controller and the desktop are always in lockstep. The native
# branch carries tinyagentos/ (incl. the first-run API). The embedded top-level
# install.sh is NOT used here: it pins a stale TAOS_INSTALL_COMMIT (66accad8b, #1899)
# and copies a data/config.yaml that does not exist; its bug is a separate card.
CONTROLLER_INSTALL_DIR="${TAOS_CONTROLLER_INSTALL_DIR:-/opt/tinyagentos}"

console_msg() {
    # Leave a clear message on the console so a person at the machine sees why first boot failed.
    # Appends: the failure reason and the retry note are both shown, not just the last one.
    local msg="$1"
    printf '%s\n' "$msg" > /dev/console 2>/dev/null || true
    mkdir -p "${TAOS_ROOT%/}/run" 2>/dev/null || true
    printf '%s\n' "$msg" >> "${TAOS_ROOT%/}/run/endboot" 2>/dev/null || true
}

log() {
    local msg="[$(date '+%Y-%m-%d %H:%M:%S')] $*"
    echo "$msg" | tee -a "$LOG_FILE"
}

die() {
    log "ERROR: $*"
    console_msg "taOS first boot failed: $*"
    console_msg "The install will retry on the next boot. See /var/log/taos-firstboot.log"
    exit 1
}

# Ensure log directory exists
mkdir -p "$(dirname "$LOG_FILE")"

log "=== taOS first-boot started ==="
log "Welcome to taOS. Preparing your desktop (this runs once, then reboots into it)."

# Export TAOS_DESKTOP=local for the installer
export TAOS_DESKTOP=local

# Step 1: install the controller with the maintained scripts/install-server.sh at
# EXACTLY the commit the native bundle was built from (lead msg 10059). The embedded
# top-level install.sh is NOT used here: it pins a stale TAOS_INSTALL_COMMIT (66accad8b,
# #1899, never bumped) and then copies a data/config.yaml that does not exist (only
# config.yaml.example), so it dies with "controller installer failed" and leaves no
# controller. Its bug is a separate card. Instead: download native-latest's manifest.tsv
# first, read its `# git_sha`, install the controller at that commit (the native branch
# carries tinyagentos/, incl. the first-run API), then the bundle; verify both, so the
# controller and the desktop are always in lockstep.
log "Step 1/3: installing the taOS controller (scripts/install-server.sh at the bundle commit)..."

# Resolve the build commit of the native-latest bundle from its manifest.tsv. The
# manifest is a release asset whose first line is "# git_sha<TAB><full-sha>".
resolve_bundle_git_sha() {
    local api_url="${GH_API}/repos/${TAOS_REPO}/releases/tags/${BUNDLE_TAG}"
    local manifest_url workdir manifest
    # The manifest asset is served by id like every other release asset; resolve it from
    # the asset list, then download it. Fall back to a direct raw URL if the listing fails.
    workdir=$(mktemp -d)
    manifest="${workdir}/manifest.tsv"
    local asset_id
    asset_id=$(curl -fsSL "$api_url" 2>/dev/null \
        | python3 -c "import json,sys; d=json.load(sys.stdin); print(next((str(a['id']) for a in d.get('assets',[]) if a['name']=='manifest.tsv'),''))" 2>/dev/null || true)
    if [[ -n "$asset_id" ]]; then
        manifest_url="${GH_API}/repos/${TAOS_REPO}/releases/assets/${asset_id}"
        curl -fsSL -H "Accept: application/octet-stream" "$manifest_url" -o "$manifest" 2>>"$LOG_FILE" || true
    elif [[ -n "${manifest_url:-}" ]]; then
        # last resort: a direct URL that already names the manifest
        curl -fsSL "${manifest_url}" -o "$manifest" 2>>"$LOG_FILE" || true
    fi
    local sha
    # the manifest line is "# git_sha<TAB><full-sha>"; split on the TAB so $2 is the sha
    sha=$(grep -m1 '^# git_sha' "$manifest" 2>/dev/null | awk -F'\t' '{print $2}' || true)
    rm -rf "$workdir"
    printf '%s\n' "$sha"
}

# Download the maintained installer at the pinned commit (raw.githubusercontent serves a
# file at any commit sha), so the installer itself matches the controller commit too.
download_install_server() {
    local commit="$1" dest="$2"
    local url="https://raw.githubusercontent.com/${TAOS_REPO}/${commit}/scripts/install-server.sh"
    curl -fsSL "$url" -o "$dest" 2>>"$LOG_FILE" || return 1
    chmod 0755 "$dest"
}

BUNDLE_GIT_SHA=""
if [[ "${TAOS_FIRSTBOOT_SKIP_NETWORK:-0}" == "1" ]]; then
    # Tests stub the network: no manifest resolve, no installer download. The setup-mode
    # drop-in, the enable/start and the marker below are local and still run.
    log "controller network install stubbed (TAOS_FIRSTBOOT_SKIP_NETWORK=1)"
else
    BUNDLE_GIT_SHA=$(resolve_bundle_git_sha)
    if [[ -z "$BUNDLE_GIT_SHA" ]]; then
        die "could not read the bundle git_sha from the ${BUNDLE_TAG} manifest.tsv (controller + desktop must be in lockstep)"
    fi
    log "Bundle build commit (from manifest.tsv): $BUNDLE_GIT_SHA"
fi

# The setup-mode drop-in must be in place BEFORE the controller is installed/started:
# scripts/install-server.sh does `systemctl enable --now tinyagentos` and then waits for
# the controller's port, so the unit would briefly come up on the normal (LAN-reachable)
# bind unless TAOS_SETUP_MODE=local is already set. Per the fix round item 2 (lead msg
# 10052) the controller must come up bound to 127.0.0.1 only. The first-run complete
# route later removes the drop-in and restarts (controller) or stops+disables (join).
log "Installing the setup-mode drop-in (controller binds 127.0.0.1 only)..."
SETUP_DROPIN_DIR="${TAOS_ROOT%/}/etc/systemd/system/tinyagentos.service.d"
mkdir -p "$SETUP_DROPIN_DIR"
cat > "${SETUP_DROPIN_DIR}/10-taos-setup-mode.conf" <<'EOF'
# taOS first-run setup mode (installed by taos-firstboot.sh, fix round item 2).
# While this drop-in is present the controller binds 127.0.0.1 only, so the Setup
# app and TUI can reach the API and nothing on the LAN can. The first-run complete
# route removes it and restarts (controller) or stops+disables (join) the unit.
[Service]
Environment=TAOS_SETUP_MODE=local
EOF
$SYSTEMCTL_CMD daemon-reload 2>&1 | tee -a "$LOG_FILE" || true

if [[ "${TAOS_FIRSTBOOT_SKIP_NETWORK:-0}" != "1" ]]; then
    # Install the controller at the bundle commit. install-server.sh clones TAOS_BRANCH and
    # (on a re-run) resets to FETCH_HEAD; we pin the exact commit by passing it as
    # TAOS_BRANCH, which git resolves for fetch even though `clone --branch` needs a ref.
    # TAOS_SKIP_QMD=1: a fresh desktop VM has no model backend and qmd is out of scope here.
    CONTROLLER_WORKDIR=$(mktemp -d)
    CONTROLLER_INSTALLER="${CONTROLLER_WORKDIR}/install-server.sh"
    if ! download_install_server "$BUNDLE_GIT_SHA" "$CONTROLLER_INSTALLER"; then
        die "could not download scripts/install-server.sh at commit $BUNDLE_GIT_SHA"
    fi
    log "Running scripts/install-server.sh at $BUNDLE_GIT_SHA (install dir $CONTROLLER_INSTALL_DIR)..."
    if ! TAOS_BRANCH="$BUNDLE_GIT_SHA" \
         TAOS_INSTALL_DIR="$CONTROLLER_INSTALL_DIR" \
         TAOS_SKIP_QMD=1 \
         TAOS_DESKTOP=local \
         bash "$CONTROLLER_INSTALLER" 2>&1 | tee -a "$LOG_FILE"; then
        die "controller installer (scripts/install-server.sh at $BUNDLE_GIT_SHA) failed"
    fi
    rm -rf "$CONTROLLER_WORKDIR"

    # Verify the controller landed at the bundle commit (lockstep). install-server.sh's
    # checkout-update path resets to the fetched ref, which for a sha TAOS_BRANCH is that
    # exact commit; confirm it rather than trust it.
    if [[ -d "${CONTROLLER_INSTALL_DIR}/.git" ]]; then
        ACTUAL_SHA=$(git -C "$CONTROLLER_INSTALL_DIR" rev-parse HEAD 2>/dev/null || true)
        if [[ "$ACTUAL_SHA" != "$BUNDLE_GIT_SHA" ]]; then
            die "controller checkout is at ${ACTUAL_SHA:-<none>}, not the bundle commit $BUNDLE_GIT_SHA (controller + desktop must be in lockstep)"
        fi
        log "Controller verified at the bundle commit $BUNDLE_GIT_SHA."
    else
        log "WARNING: no git checkout at $CONTROLLER_INSTALL_DIR; skipping the commit verification."
    fi
fi

# install-server.sh enables+starts tinyagentos (now with the setup-mode drop-in in place,
# so it binds 127.0.0.1 only). Make sure the unit is enabled and running in setup mode.
$SYSTEMCTL_CMD enable tinyagentos.service 2>&1 | tee -a "$LOG_FILE" || true
$SYSTEMCTL_CMD start tinyagentos.service 2>&1 | tee -a "$LOG_FILE" || true
log "Controller installed + started in LOCAL setup mode (drop-in: ${SETUP_DROPIN_DIR}/10-taos-setup-mode.conf)."

# The first-run setup marker (fix round item 3, lead msg 10052). The native session's
# gate (taos-shell-session) checks for /var/lib/taos/first-run-pending; when it is
# present the session launches taos-setup full screen at first graphical login. First
# boot creates the marker so the gate fires; the first-run complete route removes it
# (tinyagentos/routes/first_run.py) so the wizard never launches again after setup.
FIRST_RUN_MARKER="${TAOS_ROOT%/}/var/lib/taos/first-run-pending"
mkdir -p "$(dirname "$FIRST_RUN_MARKER")"
: > "$FIRST_RUN_MARKER"
log "Created first-run marker: $FIRST_RUN_MARKER"

# Step 2: download the native desktop bundle (native-latest), verify the sha256, extract into /.
# The bundle is the relocatable /opt/taos runtime (Qt shell and apps) published by the
# native-bundle CI job; unpacking it into / lands /opt/taos and the desktop pieces.
log "Step 2/3: installing the native desktop bundle ($BUNDLE_TAG)..."

download_bundle() {
    local workdir="$1"
    local api_url="${GH_API}/repos/${TAOS_REPO}/releases/tags/${BUNDLE_TAG}"
    # Resolve the bundle asset name and its download URL from the release's asset list.
    local asset_name download_url sha_url
    asset_name=$(curl -fsSL "$api_url" \
        | grep -oE "\"name\": *\"${BUNDLE_GLOB}\"" \
        | head -n 1 \
        | sed -E 's/.*"name": *"([^"]+)".*/\1/')
    if [[ -z "$asset_name" ]]; then
        # fall back to the conventional name when the API listing is unavailable
        asset_name=$(curl -fsSL "$api_url" \
            | python3 -c "import json,sys; d=json.load(sys.stdin); print(next((a['name'] for a in d.get('assets',[]) if a['name'].startswith('taos-native-') and a['name'].endswith('.tar.zst')),''))" 2>/dev/null || true)
    fi
    if [[ -z "$asset_name" ]]; then
        die "could not resolve the native desktop bundle asset on ${BUNDLE_TAG}"
    fi
    download_url="${GH_API}/repos/${TAOS_REPO}/releases/assets/$(curl -fsSL "$api_url" | python3 -c "import json,sys; d=json.load(sys.stdin); print(next((str(a['id']) for a in d.get('assets',[]) if a['name']=='$asset_name'),''))" 2>/dev/null)"
    sha_url="${download_url%/*}/${asset_name}.sha256"
    log "downloading ${asset_name} from ${BUNDLE_TAG}"
    # GitHub serves release assets by id with Accept: octet-stream (the /assets/<id> URL redirects)
    curl -fsSL -H "Accept: application/octet-stream" "$download_url" -o "${workdir}/${asset_name}"
    curl -fsSL "$sha_url" -o "${workdir}/${asset_name}.sha256"
    printf '%s\n' "$asset_name"
}

verify_and_extract() {
    local workdir="$1" asset_name="$2"
    local archive="${workdir}/${asset_name}"
    log "verifying the sha256 of ${asset_name}"
    ( cd "$workdir" && sha256sum --check "${asset_name}.sha256" >>"$LOG_FILE" 2>&1 ) \
        || die "sha256 verification failed for ${asset_name} (the download is corrupt or tampered with)"
    log "extracting ${asset_name} into /"
    tar --zstd -xf "$archive" -C "${TAOS_ROOT%=}" 2>>"$LOG_FILE" \
        || die "could not extract ${asset_name} into /"
}

# Test override: TAOS_FIRSTBOOT_BUNDLE points at a pre-downloaded archive + .sha256 pair, and
# TAOS_FIRSTBOOT_SKIP_NETWORK=1 skips the release lookup entirely (used by the tests).
if [[ "${TAOS_FIRSTBOOT_SKIP_NETWORK:-0}" == "1" ]]; then
    log "network steps stubbed (TAOS_FIRSTBOOT_SKIP_NETWORK=1); using the local bundle if present"
    if [[ -n "${TAOS_FIRSTBOOT_BUNDLE:-}" && -f "$TAOS_FIRSTBOOT_BUNDLE" ]]; then
        verify_and_extract "$(dirname "$TAOS_FIRSTBOOT_BUNDLE")" "$(basename "$TAOS_FIRSTBOOT_BUNDLE")"
    fi
else
    workdir=$(mktemp -d)
    # shellcheck disable=SC2031  # asset_name is assigned by download_bundle in this subshell
    asset_name=$(download_bundle "$workdir")
    verify_and_extract "$workdir" "$asset_name"
    rm -rf "$workdir"
fi

log "Native desktop bundle installed."

# Step 3: post-install steps and the KWin desktop session.
# The desktop session is KWin from Debian 13 (the preseed installed kwin-wayland and the minimal
# KDE session pieces). Set the session so the next login lands on the taOS KWin session.
log "Step 3/3: setting up the KWin desktop session and post-install steps..."

setup_kwin_session() {
    # A KWin Wayland session for the taOS desktop. Debian 13 ships kwin-wayland; the session
    # file is a minimal Wayland session that starts KWin (no full KDE desktop). Written under
    # /usr/share/wayland-sessions so the display manager offers it as "taOS".
    local session_dir="${TAOS_ROOT%/}/usr/share/wayland-sessions"
    mkdir -p "$session_dir"
    cat > "${session_dir}/taOS.desktop" <<'EOF'
[Desktop Entry]
Name=taOS
Comment=taOS native desktop (KWin Wayland)
Exec=/usr/lib/taos-desktop/taos-session
Type=Application
DesktopNames=taOS
EOF
    # The session script: starts KWin as the Wayland compositor. The native bundle installs the
    # shell and apps under /opt/taos. KWin runs with --exit-with-session pointing at the inner
    # launcher: KWin starts the launcher once the Wayland server is up, and exits when the
    # launcher exits (the same mechanism the native KWin session uses; kwin_wayland has no
    # --taos-shell option).
    local session_bin="${TAOS_ROOT%/}/usr/lib/taos-desktop"
    mkdir -p "$session_bin"
    cat > "${session_bin}/taos-session" <<'EOF'
#!/bin/sh
# taOS desktop session: KWin as the Wayland compositor, the inner launcher once it is up.
set -eu
# the native bundle's shell env (PATH, Qt runtime, the shell pieces) if present
[ -f /etc/taos/shell.env ] && . /etc/taos/shell.env
# KWin hosts the taOS shell; --exit-with-session runs the inner launcher after the Wayland
# server is up and exits when the launcher exits.
exec kwin_wayland --socket wayland-1 --xwayland \
    --exit-with-session /usr/lib/taos-desktop/taos-session-inner
EOF
    chmod 0755 "${session_bin}/taos-session"
    # The post-compositor launcher (fix round item 3, lead msg 10052): runs after KWin is up.
    # While first-run isn't complete (the marker created by taos-firstboot.sh, removed by the
    # first-run complete route) it starts the Setup wizard full screen, so the person sees it
    # at the first graphical login and never after.
    cat > "${session_bin}/taos-session-inner" <<'EOF'
#!/bin/sh
# taOS session inner: runs after KWin is up (--exit-with-session). First-run autostart only:
# the Setup wizard opens full screen while first-run is incomplete; the native desktop shell
# itself is started by the installed session (the ISO's minimal desktop has no shell yet).
if [ -f /var/lib/taos/first-run-pending ]; then
    exec taos-setup --fullscreen
fi
# first run already complete: nothing to launch on the minimal ISO desktop.
exit 0
EOF
    chmod 0755 "${session_bin}/taos-session-inner"
}

# The session files are local writes (no network): always set them up, even when the
# network steps are stubbed, so the ISO's desktop session exists whatever the install
# mode (and so the tests can exercise them).
setup_kwin_session

log "Installer completed successfully"

# Mark first-boot as done
mkdir -p "$(dirname "$DONE_FILE")"
touch "$DONE_FILE"
log "Created $DONE_FILE"

# Disable the first-boot service so it doesn't run again
if $SYSTEMCTL_CMD disable taos-firstboot.service 2>&1 | tee -a "$LOG_FILE"; then
    log "Disabled taos-firstboot.service"
else
    log "WARNING: Failed to disable taos-firstboot.service"
fi

log "=== taOS first-boot completed ==="
console_msg "taOS first boot finished. Rebooting into your taOS desktop."
exit 0
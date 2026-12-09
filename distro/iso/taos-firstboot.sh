#!/usr/bin/env bash
# taOS first-boot script.
#
# Runs once after the Debian 13 base install, on the first boot of the taOS netinst ISO:
#   1. installs the taOS controller with the maintained scripts/install-server.sh at
#      EXACTLY the commit the native bundle was built from (read from native-latest's
#      manifest.tsv, fetched from the plain /releases/download/ URL), so controller +
#      desktop are always in lockstep (lead msg 10059; plain URLs only, lead msg 10080);
#   2. downloads the native desktop bundle (the rolling `native-latest` prerelease asset
#      taos-native-<version>-amd64.tar.zst, named from the manifest's `# version`),
#      verifies its sha256, and extracts it into /;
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

# The public taOS releases (network install only; override for testing).
# Lead msg 10080: the plain, UNLIMITED release-download URLs, never the GitHub
# JSON API. The anonymous GitHub API is rate-limited to 60 requests/hour per IP,
# so behind a shared/CGNAT IP a real install fails (agy-dev hit 403 from this
# LAN) and first boot died with "could not read the bundle git_sha". The
# manifest, the bundle and its .sha256 all live at
# https://github.com/<repo>/releases/download/native-latest/<name>.
TAOS_REPO="${TAOS_REPO:-jaylfc/taOS}"
RELEASE_BASE="${TAOS_RELEASE_BASE:-https://github.com/${TAOS_REPO}/releases/download}"
# The native desktop bundle is published to the rolling `native-latest` prerelease
BUNDLE_TAG="${TAOS_BUNDLE_TAG:-native-latest}"
RELEASE_URL="${RELEASE_BASE}/${BUNDLE_TAG}"
MANIFEST_URL="${RELEASE_URL}/manifest.tsv"
# Retries for every download: the network can come up late on first boot (lead
# msg 10080). Four attempts with a 5s/10s/20s backoff, then a clear failure.
DOWNLOAD_ATTEMPTS="${TAOS_FIRSTBOOT_DOWNLOAD_ATTEMPTS:-4}"
DOWNLOAD_BACKOFF_BASE="${TAOS_FIRSTBOOT_DOWNLOAD_BACKOFF:-5}"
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

# download_with_retry URL DEST: download with retries and backoff (lead msg
# 10080: "Retry each download a few times with backoff (network can come up
# late), and fail with a clear message naming the URL"). The caller's `set -e`
# is suspended while the attempt runs so a failing curl is handled here rather
# than killing the script; on success the DEST holds the body.
download_with_retry() {
    local url="$1" dest="$2" attempt=1 wait
    while :; do
        # curl --retry would help too, but the backoff here also covers the case
        # where the network interface is not up yet at all.
        if curl -fsSL --connect-timeout 15 --max-time 600 "$url" -o "$dest" 2>>"$LOG_FILE"; then
            return 0
        fi
        if [[ "$attempt" -ge "$DOWNLOAD_ATTEMPTS" ]]; then
            log "ERROR: download failed after ${attempt} attempts: ${url}"
            return 1
        fi
        wait=$((DOWNLOAD_BACKOFF_BASE * (2 ** (attempt - 1))))
        log "download failed (attempt ${attempt}/${DOWNLOAD_ATTEMPTS}): ${url} (retrying in ${wait}s)"
        sleep "$wait"
        attempt=$((attempt + 1))
    done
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

# Resolve the build commit of the native-latest bundle from its manifest.tsv, and
# the bundle's version (the archive is named taos-native-<version>-amd64.tar.zst,
# the same name the release publishes). The manifest is fetched from the plain,
# unlimited release-download URL (lead msg 10080: the anonymous GitHub JSON API
# is rate-limited 60/hour per IP and 403s behind shared/CGNAT IPs).
# Prints "<sha> <version>"; the manifest line is "# git_sha<TAB><full-sha>" so it
# is split on the TAB.
resolve_bundle_manifest() {
    local workdir manifest url="$MANIFEST_URL" sha version
    workdir=$(mktemp -d)
    manifest="${workdir}/manifest.tsv"
    if ! download_with_retry "$url" "$manifest"; then
        rm -rf "$workdir"
        die "could not download the ${BUNDLE_TAG} manifest.tsv from ${url} (controller + desktop must be in lockstep)"
    fi
    sha=$(grep -m1 '^# git_sha' "$manifest" 2>/dev/null | awk -F'\t' '{print $2}' || true)
    version=$(grep -m1 '^# version' "$manifest" 2>/dev/null | awk -F'\t' '{print $2}' || true)
    rm -rf "$workdir"
    printf '%s %s\n' "$sha" "$version"
}

# Download the maintained installer at the pinned commit (raw.githubusercontent serves a
# file at any commit sha), so the installer itself matches the controller commit too.
download_install_server() {
    local commit="$1" dest="$2"
    local url="https://raw.githubusercontent.com/${TAOS_REPO}/${commit}/scripts/install-server.sh"
    download_with_retry "$url" "$dest" || return 1
    chmod 0755 "$dest"
}

BUNDLE_GIT_SHA=""
BUNDLE_VERSION=""
if [[ "${TAOS_FIRSTBOOT_SKIP_NETWORK:-0}" == "1" ]]; then
    # Tests stub the network: no manifest resolve, no installer download. The setup-mode
    # drop-in, the enable/start and the marker below are local and still run.
    log "controller network install stubbed (TAOS_FIRSTBOOT_SKIP_NETWORK=1)"
else
    # NOT `read ... < <(resolve_bundle_manifest)`: process substitution runs the
    # function in a subshell, so its die() would exit only the subshell and the
    # main script would continue with empty values. A result file keeps die() in
    # this shell.
    MANIFEST_RESULT=$(mktemp)
    resolve_bundle_manifest > "$MANIFEST_RESULT"
    read -r BUNDLE_GIT_SHA BUNDLE_VERSION < "$MANIFEST_RESULT"
    rm -f "$MANIFEST_RESULT"
    if [[ -z "$BUNDLE_GIT_SHA" ]]; then
        die "could not read the bundle git_sha from the ${BUNDLE_TAG} manifest.tsv at ${MANIFEST_URL} (controller + desktop must be in lockstep)"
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
    # Install the controller at the bundle commit (lead msg 10096, VM run 4 blocker).
    # scripts/install-server.sh's FRESH path runs `git clone --branch $TAOS_BRANCH`,
    # and `clone --branch` needs a REF, not a sha -- with TAOS_BRANCH=<sha> git fails
    # ("Remote branch <sha> not found"). The sha pin only works on the installer's
    # UPDATE path (fetch --depth 1 origin <sha> + reset --hard FETCH_HEAD). So FIRST
    # BOOT pins the checkout itself: clone the repo into the install dir and
    # `checkout --detach <sha>` (fetching the sha if it is not reachable from a
    # branch head), then run install-server.sh, which finds .git present and takes
    # the UPDATE path pinned to the same sha. The "checkout landed at sha" check
    # below then confirms the lockstep.
    # TAOS_SKIP_QMD=1: a fresh desktop VM has no model backend and qmd is out of scope here.
    CONTROLLER_REPO_URL="${TAOS_CONTROLLER_REPO_URL:-https://github.com/${TAOS_REPO}.git}"
    if [[ -d "${CONTROLLER_INSTALL_DIR}/.git" ]]; then
        log "Controller checkout already present at $CONTROLLER_INSTALL_DIR; re-pinning to $BUNDLE_GIT_SHA..."
        if ! git -C "$CONTROLLER_INSTALL_DIR" cat-file -e "${BUNDLE_GIT_SHA}^{commit}" 2>/dev/null; then
            git -C "$CONTROLLER_INSTALL_DIR" fetch --depth 1 origin "$BUNDLE_GIT_SHA" 2>&1 | tee -a "$LOG_FILE" \
                || die "could not fetch the bundle commit $BUNDLE_GIT_SHA into the existing controller checkout at $CONTROLLER_INSTALL_DIR"
        fi
    else
        if [[ -e "$CONTROLLER_INSTALL_DIR" ]]; then
            die "$CONTROLLER_INSTALL_DIR exists but is not a git checkout; refusing to clobber it"
        fi
        log "Cloning $CONTROLLER_REPO_URL into $CONTROLLER_INSTALL_DIR..."
        mkdir -p "$(dirname "$CONTROLLER_INSTALL_DIR")"
        git clone "$CONTROLLER_REPO_URL" "$CONTROLLER_INSTALL_DIR" 2>&1 | tee -a "$LOG_FILE" \
            || die "could not clone $CONTROLLER_REPO_URL into $CONTROLLER_INSTALL_DIR"
        if ! git -C "$CONTROLLER_INSTALL_DIR" cat-file -e "${BUNDLE_GIT_SHA}^{commit}" 2>/dev/null; then
            # Not reachable from any branch head (e.g. rebased away after the bundle
            # was built): fetch that exact commit (lead msg 10096).
            log "Bundle commit $BUNDLE_GIT_SHA is not on a branch head; fetching it directly..."
            git -C "$CONTROLLER_INSTALL_DIR" fetch --depth 1 origin "$BUNDLE_GIT_SHA" 2>&1 | tee -a "$LOG_FILE" \
                || die "could not fetch the bundle commit $BUNDLE_GIT_SHA from $CONTROLLER_REPO_URL"
        fi
    fi
    log "Checking out the controller at the bundle commit $BUNDLE_GIT_SHA (detached)..."
    git -C "$CONTROLLER_INSTALL_DIR" checkout --detach "$BUNDLE_GIT_SHA" 2>&1 | tee -a "$LOG_FILE" \
        || die "could not check out the bundle commit $BUNDLE_GIT_SHA in $CONTROLLER_INSTALL_DIR"

    CONTROLLER_WORKDIR=$(mktemp -d)
    CONTROLLER_INSTALLER="${CONTROLLER_WORKDIR}/install-server.sh"
    if ! download_install_server "$BUNDLE_GIT_SHA" "$CONTROLLER_INSTALLER"; then
        die "could not download scripts/install-server.sh at commit $BUNDLE_GIT_SHA"
    fi
    log "Running scripts/install-server.sh at $BUNDLE_GIT_SHA (install dir $CONTROLLER_INSTALL_DIR)..."
    # The checkout is already pinned, so install-server.sh takes its UPDATE path
    # (fetch --depth 1 origin <sha> + reset --hard FETCH_HEAD), which resolves a sha;
    # its FRESH path (`clone --branch <sha>`) never runs.
    if ! TAOS_BRANCH="$BUNDLE_GIT_SHA" \
         TAOS_REPO="$CONTROLLER_REPO_URL" \
         TAOS_INSTALL_DIR="$CONTROLLER_INSTALL_DIR" \
         TAOS_SKIP_QMD=1 \
         TAOS_DESKTOP=local \
         bash "$CONTROLLER_INSTALLER" 2>&1 | tee -a "$LOG_FILE"; then
        die "controller installer (scripts/install-server.sh at https://raw.githubusercontent.com/${TAOS_REPO}/${BUNDLE_GIT_SHA}/scripts/install-server.sh) failed"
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
# The archive is named taos-native-<version>-amd64.tar.zst, where <version> is the
# manifest's `# version` field (the same name the release publishes), and its .sha256
# sits beside it at the same /releases/download/ path (lead msg 10080: plain,
# unlimited URLs only).
log "Step 2/3: installing the native desktop bundle ($BUNDLE_TAG)..."

download_bundle() {
    local workdir="$1"
    local asset_name="taos-native-${BUNDLE_VERSION}-amd64.tar.zst"
    local archive_url="${RELEASE_URL}/${asset_name}"
    local sha_url="${archive_url}.sha256"
    if [[ -z "$BUNDLE_VERSION" ]]; then
        die "the ${BUNDLE_TAG} manifest.tsv has no '# version' field, so the bundle name (taos-native-<version>-amd64.tar.zst) cannot be resolved at ${MANIFEST_URL}"
    fi
    log "downloading ${asset_name} from ${archive_url}"
    download_with_retry "$archive_url" "${workdir}/${asset_name}" \
        || die "could not download ${asset_name} from ${archive_url}"
    download_with_retry "$sha_url" "${workdir}/${asset_name}.sha256" \
        || die "could not download ${asset_name}.sha256 from ${sha_url}"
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
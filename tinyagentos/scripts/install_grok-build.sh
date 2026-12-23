#!/bin/bash
# Install the Grok Build CLI agent inside an LXC agent container.
# Grok Build's terminal tool is the `grok` binary (one static executable per
# OS/arch). Each taOS message becomes one headless `grok` run driven by the
# taOS bridge (taos-grok-build-bridge.service); there is no long-lived grok
# server. Credentials are NOT handled here: the person signs in once with
# `grok login --device-auth` in the container shell (their own Grok /
# SuperGrok subscription), or the deployer writes an optional xAI key to
# /root/.config/taos/grok.env. This installer never prints, logs or writes
# any key.
set -euo pipefail

log() { echo "[$(date -u +%H:%M:%S)] grok-build-install: $*"; }

# Pin the CLI version and the sha256 of each architecture's binary. These
# hashes were taken from the versioned download URLs below. Upstream publishes
# no checksum file, so a bump is a card: download both binaries, hash them,
# smoke-test `grok --help`, update all three lines together.
GROK_CLI_VERSION="1.0.112"
GROK_SHA256_X86_64="ceafd11e39f97a608b7ff467bc7830a4f2102ae5ca2465445f032c12e2233145"
GROK_SHA256_AARCH64="9c6df4f65f27989298260b52bc206404472b2b878b803cf094115fbac07b9d27"

# fetch_verified_grok <dest>: download the pinned binary for $arch and move it
# to <dest> only when its sha256 matches the pin. A mismatch leaves nothing.
fetch_verified_grok() {
    local dest="$1" want tmp
    case "${arch}" in
        x86_64) want="${GROK_SHA256_X86_64}" ;;
        aarch64) want="${GROK_SHA256_AARCH64}" ;;
        *) log "unsupported architecture ${arch}"; return 1 ;;
    esac
    tmp="$(mktemp "${dest}.XXXXXX")"
    if ! curl -fsSL --proto '=https' -o "${tmp}" "https://x.ai/cli/grok-${GROK_CLI_VERSION}-linux-${arch}"; then
        rm -f "${tmp}"
        log "download of grok ${GROK_CLI_VERSION} failed"
        return 1
    fi
    if ! echo "${want}  ${tmp}" | sha256sum -c --status -; then
        rm -f "${tmp}"
        log "FATAL: grok ${GROK_CLI_VERSION} (${arch}) failed its sha256 check; not installed"
        return 1
    fi
    chmod 755 "${tmp}"
    mv -f "${tmp}" "${dest}"
}

# (1) The grok binary, pinned and checksum-verified.
case "$(uname -m)" in
    x86_64|amd64) arch="x86_64" ;;
    aarch64|arm64) arch="aarch64" ;;
    *) arch="$(uname -m)" ;;
esac
log "installing grok ${GROK_CLI_VERSION} (${arch}) to /usr/local/bin/grok"
fetch_verified_grok /usr/local/bin/grok
/usr/local/bin/grok --version </dev/null

# (2) No self-update: the pin and its checksum are the contract. The bridge
# unit sets GROK_DISABLE_AUTOUPDATER=1 for every turn; this covers the
# person's own shell (where they run `grok login`).
echo 'export GROK_DISABLE_AUTOUPDATER=1' > /etc/profile.d/taos-grok.sh
chmod 644 /etc/profile.d/taos-grok.sh
# The CLI's own persistent switch (works for non-login shells too). An
# existing config is left alone.
mkdir -p /root/.grok
if [ ! -e /root/.grok/config.toml ]; then
    printf '[cli]\nauto_update = false\n' > /root/.grok/config.toml
fi

# (3) Workspace. A git repo, so grok's project discovery stops here.
mkdir -p /root/grok-work
if [ ! -d /root/grok-work/.git ]; then
    log "initialising git workspace /root/grok-work"
    git -C /root/grok-work init -q
fi

# (4a) Bridge dependency: grok_build_bridge imports httpx (taos_client.py).
# Prefer the apt package; fall back to pip. Verified before the unit is
# enabled so a missing dependency fails the install instead of crash-looping.
log "installing python3-httpx (bridge dependency)"
if ! apt-get install -y -qq python3-httpx 2>/dev/null; then
    log "apt has no python3-httpx candidate, falling back to pip"
    python3 -m pip install --break-system-packages httpx
fi
if ! python3 -c "import httpx"; then
    log "FATAL: httpx still unimportable after install; the bridge would crash-loop"
    exit 1
fi

# (4b) Bridge: the deployer pushes tinyagentos/scripts/grok_build_bridge/*.py
# to /tmp/grok_build_bridge/ before running this script. No directory (older
# deployer), no bridge: grok can still be used by hand in the shell.
if [ -d /tmp/grok_build_bridge ]; then
    log "installing grok build bridge modules from /tmp/grok_build_bridge"
    mkdir -p /opt/taos/grok_build_bridge
    cp /tmp/grok_build_bridge/*.py /opt/taos/grok_build_bridge/

    # The bridge unit reads the bus identity (registry token, canonical id)
    # and the local API token from a 0600 env file, never from the unit
    # file: Environment= lines are world-readable via `systemctl cat`.
    # TAOS_LOCAL_TOKEN is REQUIRED: :? rejects unset AND empty, and set -e
    # aborts before the write, so an existing bridge.env is never truncated.
    : "${TAOS_LOCAL_TOKEN:?TAOS_LOCAL_TOKEN required}"
    log "writing the bridge identity env file (0600)"
    install -d -m 700 /root/.config/taos
    (umask 077
     printf 'TAOS_AGENT_TOKEN=%s\nTAOS_AGENT_CANONICAL_ID=%s\nTAOS_LOCAL_TOKEN=%s\n' \
         "${TAOS_AGENT_TOKEN:-}" "${TAOS_AGENT_CANONICAL_ID:-}" \
         "${TAOS_LOCAL_TOKEN:-}" \
         > /root/.config/taos/bridge.env)
    chmod 600 /root/.config/taos/bridge.env

    # The unit never loads the xAI key file: the bridge reads it per turn and
    # passes it to the grok child only.
    log "writing taos-grok-build-bridge.service"
    cat > /etc/systemd/system/taos-grok-build-bridge.service <<UNIT
[Unit]
Description=taOS-Grok Build bridge (taOS SSE in, one headless grok run per turn)
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/taos
Environment=PYTHONPATH=/opt/taos
Environment=HOME=/root
Environment=GROK_DISABLE_AUTOUPDATER=1
EnvironmentFile=-/root/.config/taos/bridge.env
Environment=TAOS_BRIDGE_URL=${TAOS_BRIDGE_URL:?TAOS_BRIDGE_URL required}
Environment=TAOS_AGENT_NAME=${TAOS_AGENT_NAME:?TAOS_AGENT_NAME required}
ExecStart=/usr/bin/python3 -m grok_build_bridge.main
Restart=on-failure
RestartSec=5
StandardOutput=append:/var/log/taos-grok-build-bridge.log
StandardError=append:/var/log/taos-grok-build-bridge.log

[Install]
WantedBy=multi-user.target
UNIT

    systemctl daemon-reload
    systemctl enable taos-grok-build-bridge.service
    systemctl start taos-grok-build-bridge.service
else
    log "no /tmp/grok_build_bridge directory, skipping bridge install"
fi

# (5) Framework version marker, same shape as the other installers.
mkdir -p /opt/taos
echo "grok-cli-${GROK_CLI_VERSION}" > /opt/taos/framework.version

log "done"

#!/bin/bash
# Install the Kilo CLI agent inside an LXC agent container.
# Kilo CLI is npm @kilocode/cli (bin: kilo). `kilo serve` runs a headless
# server on 127.0.0.1:5899 that systemd manages via kilo-serve.service.
# Credentials are NOT handled here: kilo reads them from
# /root/.config/taos/kilo.env (written by the credentials card) and this
# installer never prints, logs, or writes any key.
set -euo pipefail

log() { echo "[$(date -u +%H:%M:%S)] kilo-install: $*"; }

# Pin the CLI version; bumps go via a card + smoke test.
KILO_CLI_VERSION="${KILO_CLI_VERSION:-7.8.40}"

# (1) Node 22 only when node is missing or older than 20.
NODE_MAJOR="$(node -v 2>/dev/null | sed 's/^v//' | cut -d. -f1 || true)"
case "${NODE_MAJOR}" in
    ''|*[!0-9]*) NODE_MAJOR=0 ;;
esac
if [ "${NODE_MAJOR}" -lt 20 ]; then
    log "node ${NODE_MAJOR:-none} present, installing Node 22 via NodeSource"
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends nodejs
else
    log "node ${NODE_MAJOR} present, skipping Node install"
fi

# (2) Kilo CLI, pinned, global. Safe to re-run: npm keeps the pinned version.
log "installing @kilocode/cli@${KILO_CLI_VERSION} (npm global)"
npm install -g --silent "@kilocode/cli@${KILO_CLI_VERSION}"

# (3) Workspace. kilo serve hangs in a non-git directory, so git init once.
mkdir -p /root/kilo-work
if [ ! -d /root/kilo-work/.git ]; then
    log "initialising git workspace /root/kilo-work"
    git -C /root/kilo-work init -q
fi

# (4) kilo-serve.service: loopback only, closed stdin, optional env file.
# EnvironmentFile has a leading '-' so the unit starts even when the
# credentials card has not written /root/.config/taos/kilo.env yet.
log "writing kilo-serve.service"
cat > /etc/systemd/system/kilo-serve.service <<UNIT
[Unit]
Description=Kilo serve (headless agent server, loopback only)
After=network.target

[Service]
Type=simple
WorkingDirectory=/root/kilo-work
Environment=PATH=/usr/local/bin:/usr/bin:/bin
EnvironmentFile=-/root/.config/taos/kilo.env
ExecStart=/usr/local/bin/kilo serve --port 5899 --hostname 127.0.0.1
Restart=on-failure
RestartSec=5
StandardInput=null
StandardOutput=append:/var/log/kilo-serve.log
StandardError=append:/var/log/kilo-serve.log

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable kilo-serve.service

# (4a) Bridge dependency: kilo_bridge imports httpx (kilo_client.py,
# taos_client.py). Without it the bridge unit crash-loops with
# ModuleNotFoundError on every fresh container. Prefer the apt package;
# fall back to pip when apt has no candidate. The import is verified here
# (before the bridge unit is enabled below) and the install step fails
# loudly if httpx is still unimportable.
log "installing python3-httpx (bridge dependency)"
if ! apt-get install -y -qq python3-httpx 2>/dev/null; then
    log "apt has no python3-httpx candidate, falling back to pip"
    python3 -m pip install --break-system-packages httpx
fi
if ! python3 -c "import httpx"; then
    log "FATAL: httpx still unimportable after install; the bridge would crash-loop"
    exit 1
fi

# (4b) Bridge: the deployer pushes tinyagentos/scripts/kilo_bridge/*.py to
# /tmp/kilo_bridge/ before running this script. Copy them to their final home
# and wire the bridge service (kilo serve out, taOS SSE in, live push both
# ways). No bridge directory (older deployer), no bridge: the agent still
# serves kilo on loopback and can be driven by hand.
if [ -d /tmp/kilo_bridge ]; then
    log "installing kilo bridge modules from /tmp/kilo_bridge"
    mkdir -p /opt/taos/kilo_bridge
    cp /tmp/kilo_bridge/*.py /opt/taos/kilo_bridge/

    # The bridge unit reads the bus identity (registry token, canonical id)
    # and the local API token from a 0600 env file, never from the unit
    # file: Environment= lines are world-readable via `systemctl cat`.
    # TAOS_LOCAL_TOKEN is REQUIRED: the old unit-file form enforced it with
    # ${TAOS_LOCAL_TOKEN:?...}; moving it into bridge.env must not drop that
    # guard, or an unset/empty token would silently write an empty credential
    # and exit 0. :? rejects unset AND empty, and set -e aborts before the
    # write, so an existing bridge.env is never truncated.
    : "${TAOS_LOCAL_TOKEN:?TAOS_LOCAL_TOKEN required}"
    log "writing the bridge identity env file (0600)"
    install -d -m 700 /root/.config/taos
    (umask 077
     printf 'TAOS_AGENT_TOKEN=%s\nTAOS_AGENT_CANONICAL_ID=%s\nTAOS_LOCAL_TOKEN=%s\n' \
         "${TAOS_AGENT_TOKEN:-}" "${TAOS_AGENT_CANONICAL_ID:-}" \
         "${TAOS_LOCAL_TOKEN:-}" \
         > /root/.config/taos/bridge.env)
    chmod 600 /root/.config/taos/bridge.env

    log "writing taos-kilo-bridge.service"
    cat > /etc/systemd/system/taos-kilo-bridge.service <<UNIT
[Unit]
Description=taOS-Kilo bridge (taOS SSE in, kilo serve out)
After=kilo-serve.service network.target
Wants=kilo-serve.service

[Service]
Type=simple
WorkingDirectory=/opt/taos
Environment=PYTHONPATH=/opt/taos
EnvironmentFile=-/root/.config/taos/bridge.env
Environment=TAOS_BRIDGE_URL=${TAOS_BRIDGE_URL:?TAOS_BRIDGE_URL required}
Environment=TAOS_AGENT_NAME=${TAOS_AGENT_NAME:?TAOS_AGENT_NAME required}
Environment=KILO_SERVE_URL=http://127.0.0.1:5899
ExecStart=/usr/bin/python3 -m kilo_bridge.main
Restart=on-failure
RestartSec=5
StandardOutput=append:/var/log/taos-kilo-bridge.log
StandardError=append:/var/log/taos-kilo-bridge.log

[Install]
WantedBy=multi-user.target
UNIT

    systemctl daemon-reload
    systemctl enable taos-kilo-bridge.service
    systemctl start taos-kilo-bridge.service
else
    log "no /tmp/kilo_bridge directory, skipping bridge install"
fi

# (5) Framework version marker, same shape as the other installers.
mkdir -p /opt/taos
echo "kilo-cli-${KILO_CLI_VERSION}" > /opt/taos/framework.version

log "done"

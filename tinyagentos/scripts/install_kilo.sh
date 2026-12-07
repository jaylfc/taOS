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

# (5) Framework version marker, same shape as the other installers.
mkdir -p /opt/taos
echo "kilo-cli-${KILO_CLI_VERSION}" > /opt/taos/framework.version

log "done"

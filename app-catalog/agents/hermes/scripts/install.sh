#!/usr/bin/env bash
# install.sh — Hermes Agent Gateway runtime installer
# Runs once inside a fresh Debian trixie (13) LXC container.
# Idempotent: safe to re-run on an already-provisioned container.
#
# NOTE: the deployer prefers tinyagentos/scripts/install_hermes.sh (a git-tag
# pin) when present; this catalogue script is the generic `pip3 install
# hermes-agent` path. It previously pinned hermes-agent==0.2.0, which does not
# exist on PyPI (the package starts at 0.13.0), so it 404s. Pin a real release.
set -euo pipefail

echo "[hermes] installing Hermes Agent Gateway"

# ---------------------------------------------------------------------------
# 1. System dependencies
# ---------------------------------------------------------------------------
DEBIAN_FRONTEND=noninteractive apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
  python3 python3-pip python3-venv git curl ca-certificates

# ---------------------------------------------------------------------------
# 2. Install hermes-agent from PyPI
# ---------------------------------------------------------------------------
# Pin a version that actually exists on PyPI. 0.2.0 was never published (PyPI
# starts at 0.13.0); 0.19.0 is the current release and provides the `hermes`
# console script. Bumps go via a card + smoke test, matching the deploy path.
# --break-system-packages is intentional: the agent container is Debian
# (PEP 668 externally-managed-environment), and this is a dedicated
# single-purpose container, so a system-wide install is correct here.
pip3 install --break-system-packages hermes-agent==0.19.0

# Verify + resolve the binary's real path (pip may install it to
# /usr/local/bin, /usr/bin, or ~/.local/bin depending on the base image),
# so the systemd unit points at wherever it actually landed.
if ! command -v hermes >/dev/null 2>&1; then
  echo "[hermes] FATAL: hermes CLI not found after install"
  exit 1
fi
HERMES_BIN="$(command -v hermes)"

HERMES_VERSION=$(hermes --version 2>/dev/null || echo "unknown")
echo "[hermes] installed: $HERMES_VERSION ($HERMES_BIN)"

# ---------------------------------------------------------------------------
# 3. Dedicated service account + directories
# ---------------------------------------------------------------------------
# Run the gateway as an unprivileged system user rather than root. Even though
# this is an isolated single-purpose container, a non-root service user limits
# the blast radius of any gateway compromise (defence in depth).
if ! id -u hermes >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin hermes
fi

mkdir -p /var/lib/hermes /var/log/hermes
chown hermes:hermes /var/lib/hermes /var/log/hermes
chmod 750 /var/lib/hermes

# ---------------------------------------------------------------------------
# 4. Systemd unit: `gateway run` stays in the foreground, so systemd manages it
# ---------------------------------------------------------------------------
cat > /etc/systemd/system/hermes-gateway.service <<UNIT
[Unit]
Description=Hermes Agent Gateway
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=hermes
Group=hermes
EnvironmentFile=-/var/lib/hermes/env
ExecStart=${HERMES_BIN} gateway run
Restart=on-failure
RestartSec=5
WorkingDirectory=/var/lib/hermes
StandardOutput=append:/var/log/hermes/gateway.log
StandardError=append:/var/log/hermes/gateway.log

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable hermes-gateway.service

echo "[hermes] install complete (service enabled, start deferred to deployer)"
echo "[hermes] deployer must write /var/lib/hermes/env (chown hermes:hermes,"
echo "         chmod 640 — it holds the agent API key) with:"
echo "        HERMES_PROFILE=taos-agent"
echo "        HERMES_HOME=/var/lib/hermes"
echo "        TAOS_BRIDGE_URL=<url>"
echo "        TAOS_AGENT_API_KEY=<key>"

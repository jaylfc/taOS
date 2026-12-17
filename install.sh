#!/bin/bash
# TinyAgentOS installer for stock Armbian/Debian systems without a pre-built image.
# Note: scripts/install-server.sh is the maintained Linux + macOS controller
# installer for the same job; keep both consistent (prefer scripts/install-server.sh
# for full controller + systemd + Incus provisioning).
#
# Usage:
#     curl -fsSL https://raw.githubusercontent.com/jaylfc/taOS/master/install.sh | sudo bash
#
# Environment overrides:
#     TAOS_INSTALL_DIR       where to install (default: /opt/tinyagentos)
#     TAOS_DATA_DIR          data directory (default: $TAOS_INSTALL_DIR/data)
#     TAOS_REPO              git remote (default: https://github.com/jaylfc/taOS.git)
#     TAOS_INSTALL_COMMIT    explicit commit hash or tag to check out; when unset,
#                            resolves the latest published GitHub release tag at
#                            install time (no token) and checks out that tag's commit
#     TAOS_RELEASES_API_URL  GitHub releases API endpoint override
#                            (default: https://api.github.com/repos/jaylfc/taOS/releases/latest)
#
# Hailo-10H NPU backend (Raspberry Pi 5 + AI HAT+2):
#     TAOS_HAILO_SETUP    set to 1/true to auto-run scripts/install-hailo.sh when a Hailo-10H is detected
#     TAOS_FORCE_HAILO    set to 1/true to force the Hailo-10H branch on boxes without a /dev/hailo0 node

set -e

INSTALL_DIR="${TAOS_INSTALL_DIR:-/opt/tinyagentos}"
DATA_DIR="${TAOS_DATA_DIR:-$INSTALL_DIR/data}"
TAOS_REPO="${TAOS_REPO:-https://github.com/jaylfc/taOS.git}"
CATALOG_REPO="${CATALOG_REPO:-$TAOS_REPO}"
_DEFAULT_RELEASES_API_URL="https://api.github.com/repos/jaylfc/taOS/releases/latest"
TAOS_RELEASES_API_URL="${TAOS_RELEASES_API_URL:-$_DEFAULT_RELEASES_API_URL}"
if [ -z "${TAOS_RELEASES_WEB_URL+x}" ]; then
    if [ "$TAOS_RELEASES_API_URL" = "$_DEFAULT_RELEASES_API_URL" ]; then
        TAOS_RELEASES_WEB_URL="https://github.com/jaylfc/taOS/releases/latest"
    else
        TAOS_RELEASES_WEB_URL=""
    fi
fi
TAOS_INSTALL_COMMIT="${TAOS_INSTALL_COMMIT:-}"

# Resolve the target ref to check out on a fresh install.
# Uses TAOS_INSTALL_COMMIT when explicitly set; otherwise queries the public
# GitHub releases API (no token) for the latest published release tag, falling
# back to the rate-limit-free GitHub /releases/latest web redirect if the API
# is rate-limited (e.g. HTTP 403 on shared IPs). Never falls back silently to
# an arbitrary branch head if release resolution fails.
resolve_taos_install_ref() {
    if [ -n "${TAOS_INSTALL_COMMIT:-}" ]; then
        printf '%s\n' "$TAOS_INSTALL_COMMIT"
        return 0
    fi

    local api_url="${TAOS_RELEASES_API_URL:-$_DEFAULT_RELEASES_API_URL}"
    local web_url="${TAOS_RELEASES_WEB_URL:-}"
    local payload tag final_url

    if payload=$(curl -fsSL \
        -H "Accept: application/vnd.github+json" \
        -H "User-Agent: taOS-installer" \
        "$api_url" 2>/dev/null); then
        if tag=$(printf '%s' "$payload" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
tag = data.get("tag_name") if isinstance(data, dict) else None
if not isinstance(tag, str):
    sys.exit(1)
tag = tag.strip()
if not tag or any(c.isspace() for c in tag):
    sys.exit(1)
print(tag)
'); then
            printf '%s\n' "$tag"
            return 0
        fi
    fi

    if [ -n "$web_url" ]; then
        if final_url=$(curl -fsSL -o /dev/null -w '%{url_effective}' \
            -H "User-Agent: taOS-installer" \
            "$web_url" 2>/dev/null); then
            if tag=$(printf '%s' "$final_url" | python3 -c '
import sys, urllib.parse
url = sys.stdin.read().strip()
path = urllib.parse.urlsplit(url).path.rstrip("/")
marker = "/releases/tag/"
if marker not in path:
    sys.exit(1)
tag = urllib.parse.unquote(path.split(marker, 1)[1]).strip()
if not tag or "/" in tag or any(c.isspace() for c in tag):
    sys.exit(1)
print(tag)
'); then
                printf '%s\n' "$tag"
                return 0
            fi
        fi
    fi

    echo "ERROR: Could not resolve the latest published taOS release from $api_url." >&2
    echo "  Refusing to fall back to an arbitrary branch head." >&2
    echo "  Check network access or set TAOS_INSTALL_COMMIT=<tag-or-commit> to override." >&2
    return 1
}

# Undo a fresh clone whose checkout failed, so a retry selects the revision again
# (a leftover .git would send a rerun down the update path). A directory that did not
# exist is removed; one that existed empty is emptied again but kept (it may be a mount).
_discard_failed_clone() {
    local dir="$1" state="$2"
    case "$state" in
        absent) rm -rf "$dir" ;;
        empty) find "$dir" -mindepth 1 -maxdepth 1 -exec rm -rf {} + ;;
    esac
}

clone_and_checkout_taos() {
    local install_dir="${1:-$INSTALL_DIR}"
    local target_ref target_commit
    # The fresh-install path runs whenever .git is missing, so the directory may
    # already exist. A populated one is refused (never cloned into, never removed);
    # on a later failure only what this clone made is discarded.
    local dir_state="absent"

    target_ref=$(resolve_taos_install_ref) || return 1

    if [ -d "$install_dir" ]; then
        if [ -n "$(ls -A "$install_dir" 2>/dev/null)" ]; then
            echo "ERROR: $install_dir already exists and is not empty, but is not a taOS git checkout." >&2
            echo "  Move it aside (it may hold data/) or set TAOS_INSTALL_DIR to another path." >&2
            return 1
        fi
        dir_state="empty"
    fi

    echo "Installing TinyAgentOS to $install_dir..."
    if ! git clone "$CATALOG_REPO" "$install_dir"; then
        echo "ERROR: git clone into $install_dir failed; nothing was removed." >&2
        return 1
    fi

    if [ -n "${TAOS_INSTALL_COMMIT:-}" ]; then
        echo "Checking out requested revision $target_ref..."
        if ! git -C "$install_dir" checkout "$target_ref"; then
            echo "ERROR: Failed to checkout TAOS_INSTALL_COMMIT=$target_ref" >&2
            echo "  Verify the commit or tag exists in $CATALOG_REPO." >&2
            _discard_failed_clone "$install_dir" "$dir_state"
            return 1
        fi
    else
        echo "Checking out latest published release $target_ref..."
        if ! git -C "$install_dir" rev-parse --verify "refs/tags/$target_ref" >/dev/null 2>&1; then
            git -C "$install_dir" fetch origin "refs/tags/$target_ref:refs/tags/$target_ref" >/dev/null 2>&1 || true
        fi
        if ! target_commit=$(git -C "$install_dir" rev-list -n 1 "refs/tags/$target_ref" 2>/dev/null) || [ -z "$target_commit" ]; then
            echo "ERROR: Release tag $target_ref could not be resolved to a commit in $CATALOG_REPO." >&2
            echo "  Override with TAOS_INSTALL_COMMIT=<commit-or-tag>." >&2
            _discard_failed_clone "$install_dir" "$dir_state"
            return 1
        fi
        if ! git -C "$install_dir" checkout --detach "$target_commit"; then
            echo "ERROR: Failed to checkout commit $target_commit for release $target_ref." >&2
            echo "  Override with TAOS_INSTALL_COMMIT=<commit-or-tag>." >&2
            _discard_failed_clone "$install_dir" "$dir_state"
            return 1
        fi
    fi
}

ensure_taos_config() {
    local install_dir="${1:-$INSTALL_DIR}"
    local data_dir="${2:-$DATA_DIR}"

    mkdir -p "$data_dir"
    if [ ! -f "$data_dir/config.yaml" ]; then
        echo "Creating default config..."
        if [ -f "$install_dir/data/config.yaml.example" ]; then
            cp "$install_dir/data/config.yaml.example" "$data_dir/config.yaml"
        elif [ -f "$install_dir/data/config.yaml" ]; then
            cp "$install_dir/data/config.yaml" "$data_dir/config.yaml"
        else
            echo "ERROR: Missing config template: $install_dir/data/config.yaml.example" >&2
            return 1
        fi
    fi
}

main() {
echo "======================================"
echo "  TinyAgentOS Installer"
echo "======================================"
echo ""

# Check for root
if [ "$EUID" -ne 0 ]; then
    echo "Please run as root: sudo bash install.sh"
    exit 1
fi

# Detect architecture
ARCH=$(uname -m)
echo "Detected architecture: $ARCH"

# Install system dependencies
echo ""
echo "Installing system dependencies..."
apt-get update -qq
apt-get install -y -qq python3 python3-pip python3-venv nodejs npm git curl avahi-daemon

# Check Python version
PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "Python version: $PYTHON_VERSION"

# Clone or update TinyAgentOS
if [ -d "$INSTALL_DIR/.git" ]; then
    echo "Updating TinyAgentOS..."
    cd "$INSTALL_DIR"
    # Robust update — handles non-master branch, dirty tree, diverged history.
    # Every destructive step preceded by a recovery tag so nothing is lost silently.
    if ! git fetch origin master; then
        echo "WARNING: git fetch failed — cannot reach remote. Skipping update to avoid destroying local state."
    else
        _taos_ts=$(date +%s)
        _taos_branch=$(git rev-parse --abbrev-ref HEAD)

        # If on a non-master branch, tag and switch
        if [ "$_taos_branch" != "master" ]; then
            _taos_safe_branch=$(echo "$_taos_branch" | tr '/' '-')
            _taos_branch_tag="taos-pre-update-${_taos_safe_branch}-${_taos_ts}"
            git tag "$_taos_branch_tag" HEAD
            echo "Tagged non-master branch tip as: $_taos_branch_tag"
            git checkout master
        fi

        # Stash any dirty working tree (including untracked files)
        _taos_stashed=0
        if [ -n "$(git status --porcelain -u)" ]; then
            _taos_stash_msg="taos-update-${_taos_ts}"
            git stash push -u -m "$_taos_stash_msg"
            _taos_stashed=1
        fi

        # Attempt fast-forward; on failure tag and hard-reset
        if ! git merge --ff-only origin/master; then
            _taos_short=$(git rev-parse --short HEAD)
            _taos_recovery_tag="taos-pre-update-${_taos_short}-${_taos_ts}"
            git tag "$_taos_recovery_tag" HEAD
            echo "Diverged history detected. Local commits saved as tag: $_taos_recovery_tag"
            git reset --hard origin/master
        fi

        # Restore stash if we saved one
        if [ "$_taos_stashed" = "1" ]; then
            if ! git stash pop; then
                echo "WARNING: stash restore had conflicts. Your local changes are preserved in stash."
                echo "  Use 'git stash list' to find them (look for message: $_taos_stash_msg)."
                echo "  Apply manually with 'git stash pop' when ready."
            fi
        fi
    fi
else
    clone_and_checkout_taos "$INSTALL_DIR"
fi

cd "$INSTALL_DIR"

# Create virtual environment
if [ ! -d "$INSTALL_DIR/venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv "$INSTALL_DIR/venv"
fi

# Install TinyAgentOS
echo "Installing Python dependencies..."
"$INSTALL_DIR/venv/bin/pip" install -e "." -q

# Create data directory and default config if it doesn't exist
ensure_taos_config "$INSTALL_DIR" "$DATA_DIR"

# Run bridge subnet collision probe before touching the firewall.
if command -v incus >/dev/null 2>&1; then
    echo ""
    echo "Checking incusbr0 subnet for collisions..."
    chmod +x "$INSTALL_DIR/scripts/incus-bridge-probe.sh"
    bash "$INSTALL_DIR/scripts/incus-bridge-probe.sh"
fi

# Install host firewall scripts (allow incus bridge through docker's FORWARD DROP)
echo ""
echo "Installing host firewall scripts..."
mkdir -p /opt/tinyagentos/scripts
for fw_script in host-firewall-up.sh host-firewall-down.sh incus-bridge-probe.sh; do
    if [ ! "$INSTALL_DIR/scripts/$fw_script" -ef "/opt/tinyagentos/scripts/$fw_script" ]; then
        cp "$INSTALL_DIR/scripts/$fw_script" "/opt/tinyagentos/scripts/$fw_script"
    fi
    chmod +x "/opt/tinyagentos/scripts/$fw_script"
done
for fw_unit in tinyagentos-host-firewall.service tinyagentos-host-firewall.path tinyagentos-host-firewall.timer; do
    cp "$INSTALL_DIR/systemd/$fw_unit" /etc/systemd/system/
done
systemctl daemon-reload
systemctl enable --now tinyagentos-host-firewall.service
systemctl enable --now tinyagentos-host-firewall.path
systemctl enable --now tinyagentos-host-firewall.timer
echo "Host firewall service status: $(systemctl is-active tinyagentos-host-firewall.service)"

echo ""
echo "=== FS snapshot backstop (Layer 3 of recycle-bin) ==="
if [ -f "$INSTALL_DIR/scripts/fs-snapshot-install.sh" ]; then
  bash "$INSTALL_DIR/scripts/fs-snapshot-install.sh" || echo "fs-snapshot-install: non-fatal error; continuing install"
fi

# Install disk quota scanner script and systemd units
echo ""
echo "Installing disk quota scanner..."
if [ ! "$INSTALL_DIR/scripts/disk-quota-scan.sh" -ef "/opt/tinyagentos/scripts/disk-quota-scan.sh" ]; then
    cp "$INSTALL_DIR/scripts/disk-quota-scan.sh" /opt/tinyagentos/scripts/disk-quota-scan.sh
fi
chmod +x /opt/tinyagentos/scripts/disk-quota-scan.sh
for dq_unit in tinyagentos-disk-quota.service tinyagentos-disk-quota.timer; do
    cp "$INSTALL_DIR/systemd/$dq_unit" /etc/systemd/system/
done
systemctl daemon-reload
systemctl enable --now tinyagentos-disk-quota.timer
echo "Disk quota timer status: $(systemctl is-active tinyagentos-disk-quota.timer)"

# Migrate legacy trace paths (pre-pivot agent-home/*/.taos/trace → trace/{slug}/)
if [ -x "$INSTALL_DIR/scripts/migrate-trace-paths.sh" ]; then
  bash "$INSTALL_DIR/scripts/migrate-trace-paths.sh" "$DATA_DIR" || echo "migrate-trace-paths: non-fatal error; continuing install"
fi

# Install systemd service
echo "Installing systemd service..."
cat > /etc/systemd/system/tinyagentos.service << EOF
[Unit]
Description=TinyAgentOS Web GUI
After=network.target
Requires=tinyagentos.socket
After=tinyagentos.socket

[Service]
Type=simple
User=root
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/venv/bin/python -m tinyagentos
ExecReload=/bin/kill -HUP \$MAINPID
Restart=always
RestartSec=3
Environment=PYTHONUNBUFFERED=1
Environment=TAOS_DATA_DIR=$DATA_DIR

[Install]
WantedBy=multi-user.target
EOF

cp "$INSTALL_DIR/systemd/tinyagentos.socket" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now tinyagentos.socket
systemctl enable tinyagentos

# Detect if rkllama is available (Rockchip NPU)
if [ -e "/dev/rknpu" ]; then
    echo ""
    echo "Rockchip NPU detected! Consider installing rkllama for NPU-accelerated inference."
    echo "  sudo bash $INSTALL_DIR/scripts/install-rknpu.sh"
fi

# Detect if a Hailo-10H NPU is available (Raspberry Pi 5 + AI HAT+2).
# Only the 10H runs LLMs; an 8/8L-class device is vision-only and is skipped.
if [ -e "/dev/hailo0" ]; then
    _hailo_10h=0
    if [ "${TAOS_FORCE_HAILO:-}" = "1" ] || [ "${TAOS_FORCE_HAILO:-}" = "true" ]; then
        _hailo_10h=1
    elif command -v lspci >/dev/null 2>&1 && lspci -d 1e60: 2>/dev/null | grep -Eiq '10h|hailo-10'; then
        _hailo_10h=1
    elif command -v hailortcli >/dev/null 2>&1 && hailortcli fw-control identify 2>/dev/null | grep -Eiq '10h|hailo-10'; then
        _hailo_10h=1
    fi
    if [ "$_hailo_10h" = "1" ]; then
        echo ""
        echo "Hailo-10H NPU detected! Consider installing hailo-ollama for NPU-accelerated LLM inference."
        echo "  sudo bash scripts/install-hailo.sh"
        if [ "${TAOS_HAILO_SETUP:-}" = "1" ] || [ "${TAOS_HAILO_SETUP:-}" = "true" ]; then
            echo "TAOS_HAILO_SETUP=1 - chaining into scripts/install-hailo.sh"
            bash "$INSTALL_DIR/scripts/install-hailo.sh" --yes \
                || echo "install-hailo.sh failed - continuing install anyway"
        fi
    else
        echo ""
        echo "Hailo device detected but not a 10H (vision-class: no LLM support). Skipping hailo-ollama install."
    fi
fi

# Start TinyAgentOS
echo ""
echo "Starting TinyAgentOS..."
systemctl start tinyagentos

# Connectivity smoke test: launch an ephemeral container and probe two key
# endpoints.  Failure warns but does not abort — the user can investigate
# and restart the firewall service manually.
if command -v incus >/dev/null 2>&1; then
    echo ""
    echo "=== connectivity smoke test ==="
    incus launch images:debian/bookworm taos-netcheck --ephemeral 2>&1 | tail -3
    sleep 2
    if incus exec taos-netcheck -- timeout 10 curl -sI https://github.com >/dev/null 2>&1 \
      && incus exec taos-netcheck -- timeout 10 curl -sI https://registry.npmjs.org >/dev/null 2>&1; then
        echo "[ok] containers can reach github.com and registry.npmjs.org"
    else
        echo "[WARN] connectivity test failed from a fresh container."
        echo "  Check: iptables -L DOCKER-USER -v -n"
        echo "  Try:   sudo systemctl restart tinyagentos-host-firewall.service"
    fi
    incus delete taos-netcheck --force 2>/dev/null || true
fi

# Get IP address
IP=$(hostname -I | awk '{print $1}')

echo ""
echo "======================================"
echo "  TinyAgentOS installed successfully!"
echo "======================================"
echo ""
echo "  Open: http://$IP:6969"
echo ""
echo "  Service: systemctl status tinyagentos"
echo "  Logs:    journalctl -u tinyagentos -f"
echo ""
}

if [ "${TAOS_INSTALL_LIB_ONLY:-0}" != "1" ]; then
    main "$@"
fi

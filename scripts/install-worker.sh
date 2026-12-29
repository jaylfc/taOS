#!/usr/bin/env bash
# TinyAgentOS worker installer — Linux + macOS
# Bootstraps a worker daemon that connects to a controller, reports live
# backend capabilities, and runs inference work dispatched by the cluster
# scheduler.
#
# Usage:
#     curl -sL https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-worker.sh | bash -s -- http://controller:6969
#
# or download + inspect + run:
#     curl -O https://raw.githubusercontent.com/jaylfc/taOS/master/scripts/install-worker.sh
#     chmod +x install-worker.sh
#     ./install-worker.sh http://controller:6969
#
# The controller URL may be omitted on an interactive run: at pairing
# time the installer scans the LAN for controllers advertising via mDNS
# (#119) and offers a list to pick from, falling back to manual URL
# entry when none are found. Non-interactive runs must pass the URL,
# and so must the two-phase Linux install: phase 2 runs inside the
# worker LXC without a terminal, so discovery cannot prompt there.
#
# Environment overrides:
#     TAOS_CONTROLLER_URL     controller URL (default: first positional arg)
#     TAOS_WORKER_NAME        worker display name (default: hostname)
#     TAOS_INSTALL_DIR        where to install (default: ~/.local/share/tinyagentos-worker)
#     TAOS_BRANCH             git branch or tag (default: master)
#     TAOS_REPO               git remote (default: https://github.com/jaylfc/taOS)
#     TAOS_SKIP_BENCHMARK     if set, skip the on-join benchmark run
#     TAOS_SERVICE            install as system service: auto (default), user, skip
#     TAOS_PAIR_MANUAL        if set, use free-tier manual pairing: the worker
#                             prints its address + PIN and waits for the admin to
#                             enter both in taOS > Cluster > Add worker (no
#                             network announce/discovery)
#     TAOS_HAILO_SETUP        set to 1/true to auto-run scripts/install-hailo.sh when a Hailo-10H is detected
#     TAOS_FORCE_HAILO        set to 1/true to force the Hailo-10H branch on bench boxes without /dev/hailo0
#     TAOS_FORCE_METAL        set to 1 to force the Apple Silicon (gpu-metal) branch
#                             on a Mac whose Metal probe reports nothing (bench VMs)
#     TAOS_WORKER_RESOURCES   comma-separated resource classes to advertise,
#                             overriding the macOS detection. Set automatically
#                             on macOS: "gpu-metal,cpu-inference" on Apple
#                             Silicon, "cpu-inference" on Intel.
#     TAOS_WORKER_MODE        lxc (default): today's two-phase install into a
#                             privileged worker LXC. in-place (Linux only):
#                             join this host through the join-in-place daemon
#                             as the unprivileged `taos` system user. No worker
#                             LXC, no new storage pool, no incus init/launch,
#                             no nftables rule, no bundled Ollama; existing
#                             incus pools and containers are left alone.
#                             In-place defaults: TAOS_INSTALL_DIR=/opt/tinyagentos,
#                             state dir /var/lib/taos-cluster-worker/state. The
#                             controller URL is required; pairing runs in the
#                             foreground (PIN on this terminal) before the
#                             service starts. The only root action granted to
#                             `taos` is the one deploy helper (sudoers).
#     TAOS_INCUS_ENROLL       in-place only: 1 enrols this host's incus with
#                             the controller, as one root step after the worker
#                             service is up. The controller's key is limited to
#                             one incus project. Re-run with this set to enrol
#                             a worker that joined earlier (no new pairing).
#                             Default off; the service itself never enrols.
#     TAOS_INCUS_PROJECT      with TAOS_INCUS_ENROLL: that project (default taos)
#     TAOS_INCUS_REPLACE_LISTENER  with TAOS_INCUS_ENROLL: 1 replaces an
#                             existing core.https_address listener
#     TAOS_INCUS_PORT         in-place only: incus listener port for
#                             --incus-port; must be inside 30000-32767 and is
#                             recorded in /etc/taos/ports.tsv.
#     TAOS_ACCEPT_NVIDIA_LICENCE  1/true to accept the NVIDIA proprietary
#                             driver licence on a non-interactive run (the
#                             acceptance is recorded); interactive runs are
#                             asked y/N instead.
#     TAOS_LICENCE_ACCEPTED_BY   record this name as the licence acceptor
#                             (an owner who accepted on another channel),
#                             instead of the local user.
#     TAOS_ALLOW_REBOOT       1 to reboot after the NVIDIA driver install
#                             loads the module (off by default: the installer
#                             then only tells you to reboot).
set -euo pipefail

# ---------------------------------------------------------------------------
# Phase detection (worker-as-LXC).
#
# install-worker.sh runs in two phases:
#   1. Bare host: creates the privileged worker LXC, port-forwards :8443,
#      and incus exec's itself into the LXC for phase 2.
#   2. Inside worker LXC: installs nested incus + bees + registers with
#      controller.
#
# TAOS_INSIDE_WORKER=1 in the environment means "we're in phase 2".
# ---------------------------------------------------------------------------
PHASE="${TAOS_INSIDE_WORKER:+inside}"
PHASE="${PHASE:-host}"

CONTROLLER_URL="${TAOS_CONTROLLER_URL:-${1:-}}"
if [[ -z "$CONTROLLER_URL" ]]; then
    # No URL: an interactive install discovers controllers on the LAN via
    # mDNS at pairing time (#119). Non-interactive runs (curl | bash, CI)
    # cannot prompt, so they still require the URL up front -- except
    # phase 2 inside the worker LXC, whose console may be interactive.
    if [[ -t 0 || -n "${TAOS_INSIDE_WORKER:-}" ]]; then
        echo "[worker-install] no controller URL given: will discover controllers via mDNS at pairing time" >&2
    else
        echo "usage: install-worker.sh <controller_url>" >&2
        echo "example: install-worker.sh http://10.0.0.5:6969" >&2
        echo "tip: run interactively without a URL to discover controllers on the LAN" >&2
        exit 2
    fi
fi

# Default appends "-worker" to the host's short name so the cluster UI
# distinguishes the worker entry from the underlying machine (e.g.
# "fedora-host" becomes "fedora-worker"). Skip the suffix if the hostname
# already contains "worker" so we don't end up with "rig-worker-worker".
_default_worker_name() {
    local h h_lower
    h="$(hostname -s)"
    # Case-insensitive match so this stays consistent with the PowerShell
    # installer's -like '*worker*' (which is case-insensitive). Otherwise
    # a host called "WORKER1" would skip the suffix on Windows but get
    # "-worker" appended on Linux.
    h_lower="${h,,}"
    if [[ "$h_lower" == *worker* ]]; then
        printf '%s' "$h"
    else
        printf '%s-worker' "$h"
    fi
}
WORKER_NAME="${TAOS_WORKER_NAME:-$(_default_worker_name)}"
WORKER_MODE="${TAOS_WORKER_MODE:-lxc}"
if [[ "$WORKER_MODE" == "in-place" ]]; then
    INSTALL_DIR="${TAOS_INSTALL_DIR:-/opt/tinyagentos}"
    WORKER_USER="taos"
else
    INSTALL_DIR="${TAOS_INSTALL_DIR:-$HOME/.local/share/tinyagentos-worker}"
    WORKER_USER="${USER:-$(id -un)}"
fi
WORKER_STATE_DIR="${TAOS_WORKER_STATE_DIR:-/var/lib/taos-cluster-worker/state}"
WORKER_UNIT_PATH="/etc/systemd/system/tinyagentos-worker.service"
SUDOERS_FILE="/etc/sudoers.d/taos-worker"
HELPER_DST="/usr/local/bin/taos-deploy-helper"
PORTS_TSV="/etc/taos/ports.tsv"
# The root enrolment step runs this file from a root-owned copy, and only if it
# matches this digest: the checkout belongs to `taos` on a re-run.
ENROL_PYTHON="/usr/bin/python3"
INCUS_ENROLL_SHA256="0b3f9784f6e1a819d71cbfa25604171bc6a75184ce70c9a89ac84d6a2c1ca58a"
BRANCH="${TAOS_BRANCH:-master}"
REPO="${TAOS_REPO:-https://github.com/jaylfc/taOS}"
SERVICE_MODE="${TAOS_SERVICE:-auto}"

os_name="$(uname -s)"
arch="$(uname -m)"

log() { printf '\033[1;34m[worker-install]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[worker-install]\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31m[worker-install]\033[0m %s\n' "$*" >&2; exit 1; }

# --- in-place path guards (fix round round 2, items 1/2/4) ----------------
# Defined and called right after the variable setup, BEFORE anything touches
# disk: in-place mode sudo-mv's + chowns the install dir and mkdir/chowns the
# state dir, so a hostile override must be refused before the first mkdir.
# Both overrides are canonicalised (realpath -m, so a symlink escape resolves
# to its real target) and must point at a real subdirectory of a documented
# root: refuse a path containing "..", the root itself, or anything outside the
# roots. The roots are fixed constants: a root installer must not carry an env
# switch that turns its own guard off (round 2 item 3 removed
# TAOS_WORKER_STATE_DIR_ROOTS). These are pure path checks (realpath -m needs
# no existence), so they run before the clone or any host command.
validate_worker_state_dir() {
    local dir="${TAOS_WORKER_STATE_DIR:-}"
    [[ -z "$dir" ]] && return 0
    [[ "$dir" == *".."* ]] && die "TAOS_WORKER_STATE_DIR=$dir contains '..'; refusing"
    local canonical
    canonical="$(realpath -m "$dir" 2>/dev/null)" || die "TAOS_WORKER_STATE_DIR=$dir cannot be canonicalised; refusing"
    # At least one level below a documented root: /var/lib/taos-cluster-worker/<x>
    # or /opt/<x>/<y>. Never the root itself, and never directly under /opt
    # (/opt/<x>, whose dirname is /opt).
    # Never the install dir or inside it: that tree is moved aside and
    # re-cloned, and the state (with the signing key) would go with it.
    local install_canonical
    install_canonical="$(realpath -m "${TAOS_INSTALL_DIR:-/opt/tinyagentos}" 2>/dev/null)" || true
    if [[ -n "$install_canonical" ]] \
        && [[ "$canonical" == "$install_canonical" || "$canonical" == "$install_canonical"/* ]]; then
        die "TAOS_WORKER_STATE_DIR=$dir is inside the install dir $install_canonical; refusing"
    fi
    if [[ "$canonical" =~ ^/var/lib/taos-cluster-worker/[^/]+ ]] \
        || [[ "$canonical" =~ ^/opt/[^/]+/ ]]; then
        return 0
    fi
    die "TAOS_WORKER_STATE_DIR=$dir is not /var/lib/taos-cluster-worker/<x> or /opt/<x>/<y>; refusing"
}

validate_install_dir() {
    # In-place only: INSTALL_DIR is sudo-mv'd aside and chowned -R to taos, so
    # it must canonicalise to /opt/<name> - never /opt itself, never /, no "..",
    # no symlink escape, no arbitrary path.
    local dir="${TAOS_INSTALL_DIR:-/opt/tinyagentos}"
    [[ "$dir" == *".."* ]] && die "TAOS_INSTALL_DIR=$dir contains '..'; refusing"
    local canonical
    canonical="$(realpath -m "$dir" 2>/dev/null)" || die "TAOS_INSTALL_DIR=$dir cannot be canonicalised; refusing"
    if [[ "$canonical" =~ ^/opt/[^/]+$ ]]; then
        return 0
    fi
    die "TAOS_INSTALL_DIR=$dir is not /opt/<name>; refusing"
}

case "$WORKER_MODE" in
    lxc) ;;
    in-place) [[ "$os_name" == "Linux" ]] || die "TAOS_WORKER_MODE=in-place is Linux only" ;;
    *) die "TAOS_WORKER_MODE must be lxc or in-place (got: $WORKER_MODE)" ;;
esac

# Guard the in-place overrides before anything touches disk (item 1). lxc mode
# installs into the user's home / the worker LXC and is not guarded here.
if [[ "$WORKER_MODE" == "in-place" ]]; then
    validate_install_dir
    validate_worker_state_dir
fi

log "os=$os_name arch=$arch controller=$CONTROLLER_URL name=$WORKER_NAME"
log "install_dir=$INSTALL_DIR branch=$BRANCH"

# --- helpers (defined early so later stages can use them) ----------------

have_root_or_sudo() {
    if [[ "$(id -u)" = "0" ]]; then
        return 0
    fi
    if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
        return 0
    fi
    return 1
}

# --- flat-mode refusal ----------------------------------------------------

refuse_flat_mode_install() {
    if ! command -v incus >/dev/null 2>&1; then
        return 0
    fi
    local existing
    existing="$(incus list --format=csv -c n 2>/dev/null | grep '^taos-agent-' || true)"
    if [[ -n "$existing" ]]; then
        die "$(cat <<EOF
Existing flat-mode install detected. Worker-LXC mode is the new default.
Found existing flat-mode agent containers:

$(echo "$existing" | sed 's/^/  /')

To convert: stop all agents, run 'taos worker convert-to-lxc' on the
controller, then re-run install-worker.sh on a clean host.

This is destructive — agent containers will be recreated, but agent
identity and memory on shared cluster storage survive.
EOF
)"
    fi
}

# --- phase 1: kernel / host checks ----------------------------------------

check_kernel_features() {
    local missing=()
    [[ -f /sys/fs/cgroup/cgroup.controllers ]] || missing+=("cgroup v2")
    if ! grep -qE '^[a-z]+ +btrfs' /proc/filesystems && ! modprobe -n btrfs >/dev/null 2>&1; then
        missing+=("btrfs (in-kernel module or btrfs-progs)")
    fi
    command -v nft >/dev/null 2>&1 || missing+=("nftables")
    if [[ ${#missing[@]} -gt 0 ]]; then
        die "Missing kernel/system features: ${missing[*]}"
    fi
    log "kernel features OK (cgroup v2, btrfs, nftables)"
}

worker_disk_cap() {
    local override="${TAOS_WORKER_DISK_CAP:-}"
    if [[ -n "$override" ]]; then
        local value="${override%[GTM]B}"
        local unit="${override#"$value"}"
        case "$unit" in
            "GB") echo $((value * 1024**3)) ;;
            "TB") echo $((value * 1024**4)) ;;
            "MB") echo $((value * 1024**2)) ;;
            "")   echo "$value" ;;
            *)    die "unsupported worker-disk-cap unit: $unit" ;;
        esac
        return
    fi
    local free_kb
    free_kb="$(df -k --output=avail /var/lib 2>/dev/null | tail -1)"
    echo $(( free_kb * 1024 * 90 / 100 ))
}

# Handle a pre-existing taos-worker-pool. Three actions:
#   - backup (default): rename the pool so the user can recover any
#     containers/data, then create fresh. A marker file is dropped at
#     /var/lib/tinyagentos-worker/storage-backup.json so the controller
#     can surface the rename to the user later (the worker daemon picks
#     this up on registration; a follow-up wires the controller-side UI).
#   - delete: destroy the pool and create fresh.
#   - reuse: keep using the existing pool (legacy behaviour).
#
# Headless installs (curl|bash, no TTY on stdin) take the default
# without prompting. Interactive installs get a 20-second prompt that
# also defaults to backup on timeout — so a babysitter who steps away
# for a coffee doesn't lose data and doesn't block the script.
#
# Returns 0 if the caller should proceed to create a new pool; 1 if
# the existing pool was reused and creation should be skipped.
handle_existing_storage_pool() {
    local action="backup"
    if [[ -t 0 ]]; then
        warn "existing 'taos-worker-pool' detected — what should I do?"
        warn "  [b]ackup  rename to taos-worker-pool-backup-<timestamp> and create fresh (default)"
        warn "  [d]elete  destroy the existing pool and create fresh"
        warn "  [r]euse   keep using the existing pool (legacy behaviour)"
        printf '\033[1;33m[worker-install]\033[0m choice [b/d/r] (default b in 20s): '
        local choice=""
        if read -t 20 -r choice; then
            case "${choice,,}" in
                d|delete) action="delete" ;;
                r|reuse)  action="reuse"  ;;
                *)        action="backup" ;;
            esac
        else
            printf '\n'
            log "no input within 20s — using default (backup)"
        fi
    else
        log "non-interactive install — defaulting to backup of existing 'taos-worker-pool'"
    fi

    case "$action" in
        reuse)
            log "reusing existing storage pool"
            return 1
            ;;
        delete)
            log "deleting existing storage pool 'taos-worker-pool'"
            sudo incus storage delete taos-worker-pool </dev/null \
                || die "incus storage delete failed — a container may still be using the pool. Stop it with 'incus stop <name>' and re-run."
            ;;
        backup)
            local ts backup_name
            ts="$(date -u +%Y%m%d-%H%M%S)"
            backup_name="taos-worker-pool-backup-${ts}"
            log "renaming existing pool 'taos-worker-pool' → '$backup_name'"
            sudo incus storage rename taos-worker-pool "$backup_name" </dev/null \
                || die "incus storage rename failed — a container may still be using the pool. Stop it and re-run, or pick 'delete' if you don't need the data."
            sudo mkdir -p /var/lib/tinyagentos-worker
            sudo tee /var/lib/tinyagentos-worker/storage-backup.json >/dev/null <<EOF
{
  "backed_up_pool": "$backup_name",
  "original_name": "taos-worker-pool",
  "timestamp_utc": "$ts",
  "reason": "install-worker re-run found an existing pool; renamed for safety"
}
EOF
            log "marker written to /var/lib/tinyagentos-worker/storage-backup.json"
            ;;
    esac
    return 0
}

create_btrfs_loopback() {
    if sudo incus storage list --format=csv 2>/dev/null | awk -F',' '{print $1}' | grep -q '^taos-worker-pool$'; then
        # handle_existing_storage_pool: 0 = "backup or delete done, proceed
        # to create a fresh pool"; 1 = "reuse path, leave the pool alone".
        if handle_existing_storage_pool; then
            : # fall through to creation block below
        else
            return 0
        fi
    fi
    local cap_bytes cap_gb
    cap_bytes="$(worker_disk_cap)"
    # Convert to GB for incus size= parameter (round down, minimum 5GB)
    cap_gb=$(( cap_bytes / 1024**3 ))
    [[ "$cap_gb" -lt 5 ]] && cap_gb=5
    log "creating btrfs storage pool 'taos-worker-pool' (${cap_gb}GB)"
    # `incus storage create` accepts YAML config from stdin. When this
    # script runs via `curl | sudo bash`, stdin is the rest of the curl
    # pipe — incus tries to parse the script body as a StoragePoolPut
    # and dies with "yaml: unmarshal errors". Same trick as `incus
    # launch` below.
    sudo incus storage create taos-worker-pool btrfs "size=${cap_gb}GB" < /dev/null
}

launch_worker_lxc() {
    if sudo incus list --format=csv -c n 2>/dev/null | grep -q '^taos-worker$'; then
        log "worker LXC 'taos-worker' already exists; reusing"
        sudo incus start taos-worker 2>/dev/null </dev/null || true
        return 0
    fi
    log "launching taos-worker (Ubuntu 24.04, privileged, nesting)"
    # Redirect stdin from /dev/null: when invoked via "curl | bash", the
    # script's stdin is the curl pipe; incus launch reads from stdin for YAML
    # config and would slurp the rest of the script, causing a parse error.
    sudo incus launch images:ubuntu/24.04 taos-worker \
        --storage taos-worker-pool \
        --config security.privileged=true \
        --config security.nesting=true < /dev/null
    log "waiting for taos-worker to come up..."
    for _i in $(seq 1 30); do
        if sudo incus exec taos-worker -- true </dev/null 2>/dev/null; then
            log "taos-worker reachable"
            return 0
        fi
        sleep 2
    done
    die "taos-worker did not become reachable in 60 seconds"
}

phase1_host_prep() {
    check_kernel_features
    refuse_flat_mode_install
    log "installing host packages (incus, nftables)"
    if command -v apt >/dev/null 2>&1; then
        sudo apt update -y
        sudo apt install -y incus nftables curl btrfs-progs
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y incus nftables curl btrfs-progs
    elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm incus nftables curl btrfs-progs
    else
        die "unsupported package manager"
    fi
    sudo systemctl enable --now incus
    # Idempotency: only run init if incus isn't already initialized.
    # `incus storage list` on uninitialized incus exits non-zero with a
    # specific message about needing 'incus admin init'. On a usable incus
    # it returns the (possibly empty) storage table cleanly.
    if ! sudo incus storage list >/dev/null 2>&1; then
        # Same stdin-slurp guard as create_btrfs_loopback / launch_worker_lxc.
        sudo incus admin init --minimal </dev/null
    fi
    create_btrfs_loopback
    launch_worker_lxc
}

# --- phase 1: nftables port-forward + re-exec -----------------------------

setup_port_forward() {
    local worker_ip
    # The LXC may take a few seconds to acquire a DHCP address after the
    # exec-reachability check in launch_worker_lxc, so retry for up to 30s.
    for _i in $(seq 1 15); do
        worker_ip="$(sudo incus list taos-worker --format=csv -c 4 2>/dev/null | head -1 | awk '{print $1}')"
        [[ -n "$worker_ip" ]] && break
        sleep 2
    done
    if [[ -z "$worker_ip" ]]; then
        die "could not determine taos-worker IP for port-forward"
    fi
    log "forwarding host :8443 → ${worker_ip}:8443 via nftables"
    sudo nft add table ip taos 2>/dev/null || true
    sudo nft 'add chain ip taos prerouting { type nat hook prerouting priority -100 ; }' 2>/dev/null || true
    sudo nft 'flush chain ip taos prerouting' 2>/dev/null || true
    sudo nft "add rule ip taos prerouting tcp dport 8443 dnat to ${worker_ip}:8443"
    sudo bash -c 'nft list ruleset > /etc/nftables.conf.tmp && mv /etc/nftables.conf.tmp /etc/nftables.conf'
    sudo systemctl enable --now nftables 2>/dev/null || true
}

reexec_into_worker_lxc() {
    log "re-execing install-worker.sh inside taos-worker for phase 2"

    # The advertised incus URL the controller enrols MUST be an address the
    # controller can reach. Inside the LXC the only detectable source address
    # toward the controller is the NAT'd incusbr0 IP (e.g. 10.x), which is
    # private to this host. The reachable address is the bare host's own LAN
    # IP — the nftables rule in setup_port_forward DNATs <host>:8443 to the
    # LXC. That IP is only knowable here on the host, so detect it and pass it
    # into phase 2 as TAOS_ADVERTISE_IP.
    local advertise_ip _ctrl_host
    _ctrl_host="$(printf '%s' "$CONTROLLER_URL" | sed 's|^[^/]*/*/||; s|[:/].*||')"
    if [[ -n "$_ctrl_host" ]] && command -v ip >/dev/null 2>&1; then
        advertise_ip="$(ip -4 route get "$_ctrl_host" 2>/dev/null \
            | awk '/src/{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"
    fi
    [[ -z "$advertise_ip" ]] && advertise_ip="$(hostname -I 2>/dev/null | awk '{print $1}')"

    # </dev/null on `incus exec` so the inner bash doesn't pull from
    # the outer curl pipe — same root cause as the storage/launch fixes
    # in this file.
    sudo incus exec taos-worker -- bash -c "
        set -e
        export TAOS_INSIDE_WORKER=1
        export TAOS_CONTROLLER_URL='${CONTROLLER_URL}'
        export TAOS_WORKER_NAME='${WORKER_NAME}'
        export TAOS_BRANCH='${BRANCH}'
        export TAOS_ADVERTISE_IP='${advertise_ip}'
        curl -sL '${REPO}/raw/${BRANCH}/scripts/install-worker.sh' | bash -s -- '${CONTROLLER_URL}'
    " </dev/null
}

# --- controller pairing (shared: Linux incus path + macOS launchd path) ---
#
# Acquires the HMAC signing key and, with --register-after, does the first
# signed POST /api/cluster/workers so the controller knows this worker before
# the incus-enroll step (that endpoint 404s for unknown workers). Crypto lives
# in Python (tinyagentos.worker.pair), not shell.
#
# Runs on BOTH platforms. The Linux path calls it from
# install_and_enroll_incus(); macOS has no incus step to carry it, so the
# Darwin path calls it directly before install_macos_launchd. Without that, a
# Mac installs and starts a launchd agent whose daemon has no signing key and
# reports "not paired" forever (issue #37).
#
# --state-dir is not optional: the systemd unit and the launchd plist both set
# TAOS_WORKER_STATE_DIR=$INSTALL_DIR/.taos-worker-state, while pair.py defaults
# to ~/.local/state/taos-worker. Pairing with the default would write the key
# where the running service never looks, and the daemon would start "not
# paired" despite the pairing having succeeded on the console.
#
# Args:
#   $1 (optional) advertised worker URL. The Linux path passes the DNAT'd
#      bare-host address (https://<LAN_IP>:8443); macOS omits it so pair.py
#      infers the host's own URL.
# Returns 1 when pairing fails, so the caller can stop before installing a
# service that could never register.
pair_worker() {
    local worker_url="${1:-}"
    if [[ -z "$CONTROLLER_URL" ]]; then
        # Discover a controller on the LAN (#119). The discovery CLI
        # offers the pick list on stderr and prints only the chosen URL
        # to stdout. Without a terminal there is nothing to pick from:
        # fall back to telling the user to pass the URL explicitly.
        if [[ ! -t 0 ]]; then
            warn "no controller URL given and this run is not interactive."
            warn "  re-run with a controller URL: install-worker.sh http://<controller-ip>:6969"
            return 1
        fi
        log "no controller URL given -- scanning the LAN for taOS controllers (mDNS)..."
        # --pick prints the chosen URL on line 1 and its advertised hub
        # fingerprint on line 2. The fingerprint is passed to the pair
        # CLI below, which makes the controller prove it holds that
        # hub key before pairing -- a copied mDNS record is not enough.
        local _pick_out=""
        if _pick_out="$("$INSTALL_DIR/.venv/bin/python" -m tinyagentos.worker.discovery --pick)"; then
            CONTROLLER_URL="$(printf '%s\n' "$_pick_out" | sed -n '1p')"
            DISCOVERED_FINGERPRINT="$(printf '%s\n' "$_pick_out" | sed -n '2p')"
            log "discovered controller: $CONTROLLER_URL"
        else
            # Interactive (the -t 0 guard above already refused
            # non-interactive runs) but nothing was discovered or
            # picked: the header promises a manual URL fallback, so
            # offer it before giving up.
            warn "no controller discovered."
            printf 'Enter the controller URL by hand (blank to abort): ' >&2
            local _manual_url=""
            read -r _manual_url || _manual_url=""
            if [[ -z "$_manual_url" ]]; then
                warn "  no URL entered -- re-run with an explicit controller URL."
                return 1
            fi
            CONTROLLER_URL="$_manual_url"
            log "using manually entered controller: $CONTROLLER_URL"
        fi
    fi
    log "pairing worker '${WORKER_NAME}' with controller at $CONTROLLER_URL"
    log "  (the pairing code will be printed below: enter it in taOS > Cluster)"
    local _pair_manual_flag=()
    if [[ -n "${TAOS_PAIR_MANUAL:-}" ]]; then
        _pair_manual_flag=(--manual)
        log "  TAOS_PAIR_MANUAL set: using free-tier manual pairing (enter IP + PIN in Add worker)"
    fi
    local _pair_url_flag=()
    if [[ -n "$worker_url" ]]; then
        _pair_url_flag=(--url "$worker_url")
    fi
    local _pair_fp_flag=()
    if [[ -n "${DISCOVERED_FINGERPRINT:-}" ]]; then
        _pair_fp_flag=(--expect-fingerprint "$DISCOVERED_FINGERPRINT")
    fi
    if ! "$INSTALL_DIR/.venv/bin/python" -m tinyagentos.worker.pair \
            "$CONTROLLER_URL" \
            --name "$WORKER_NAME" \
            --state-dir "$INSTALL_DIR/.taos-worker-state" \
            ${_pair_url_flag[@]+"${_pair_url_flag[@]}"} \
            ${_pair_fp_flag[@]+"${_pair_fp_flag[@]}"} \
            ${_pair_manual_flag[@]+"${_pair_manual_flag[@]}"} \
            --register-after; then
        warn "pairing requires admin approval in taOS > Cluster."
        warn "  The code was printed above. Once approved, re-run this installer to resume."
        warn "  To resume later: run this installer again (it will skip already-done steps)."
        return 1
    fi
}

# --- incus install + controller enrollment --------------------------------
#
# Installs incus on Linux workers, configures an HTTPS listener on :8443,
# generates a one-shot trust token, and POSTs it to the controller so the
# controller can reach this worker's incus daemon for LXC service deployment.
#
# Also called from phase2_inside_lxc (inside the worker LXC) to register
# the nested incus with the controller. Must be defined before the phase
# entry-point blocks so it is available when phase2_inside_lxc() calls it.
#
# Skip with TAOS_SKIP_INCUS=1 (set automatically on macOS, where incus is
# Linux-only).  Re-running the installer is safe: each step checks whether
# it is already done before acting.

install_and_enroll_incus() {
    if [[ "$WORKER_MODE" == "in-place" ]]; then
        log "in-place mode: not installing or enrolling incus"
        return 0
    fi
    # ── 1. Install incus if absent ──────────────────────────────────────
    if command -v incus >/dev/null 2>&1; then
        log "incus already installed at $(command -v incus)"
    else
        log "installing incus"
        # Determine distro ID
        local distro_id=""
        if [[ -f /etc/os-release ]]; then
            distro_id="$(. /etc/os-release && echo "${ID:-}")"
        fi

        case "$distro_id" in
            ubuntu|debian)
                # Prefer the official incus package; fall back to the
                # zabbly repo for older releases that don't ship it yet.
                if apt-cache show incus >/dev/null 2>&1; then
                    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq incus
                else
                    log "incus not in default apt — adding zabbly repo"
                    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq curl gpg

                    # Fetch and verify Zabbly GPG key fingerprint before importing.
                    # Expected fingerprint (verified 2026-06-08 from https://pkgs.zabbly.com/key.asc
                    # and confirmed on keyserver.ubuntu.com):
                    #   4EFC 5906 96CB 15B8 7C73  A3AD 82CC 8797 C838 DCFD
                    # Update if Zabbly rotates their signing key.
                    local _zabbly_key_tmp
                    _zabbly_key_tmp="$(mktemp /tmp/zabbly-key.XXXXXX.asc)"
                    # shellcheck disable=SC2064
                    trap "rm -f '$_zabbly_key_tmp'" RETURN
                    curl -fsSL https://pkgs.zabbly.com/key.asc -o "$_zabbly_key_tmp" \
                        || { warn "failed to fetch Zabbly key — skipping Incus install"; return 0; }
                    local _zabbly_expected_fp="4EFC590696CB15B87C73A3AD82CC8797C838DCFD"
                    local _zabbly_actual_fp
                    _zabbly_actual_fp="$(gpg --with-colons --import-options show-only \
                        --import "$_zabbly_key_tmp" 2>/dev/null \
                        | awk -F: '/^fpr:/{gsub(/ /,"",$10); print $10}' | head -1)"
                    _zabbly_actual_fp="${_zabbly_actual_fp//[[:space:]]/}"
                    if [[ "$_zabbly_actual_fp" != "$_zabbly_expected_fp" ]]; then
                        warn "Zabbly key fingerprint mismatch: expected $_zabbly_expected_fp, got '$_zabbly_actual_fp'"
                        warn "  Refusing to import — skipping Incus install via Zabbly"
                        return 0
                    fi
                    log "Zabbly key fingerprint ok (${_zabbly_actual_fp:0:16}…)"
                    sudo gpg --dearmor -o /usr/share/keyrings/zabbly.gpg < "$_zabbly_key_tmp"
                    # Resolve the release codename for the apt sources line
                    local codename
                    codename="$(. /etc/os-release && echo "${VERSION_CODENAME:-${UBUNTU_CODENAME:-}}")"
                    echo "deb [signed-by=/usr/share/keyrings/zabbly.gpg] https://pkgs.zabbly.com/incus/stable ${codename} main" \
                        | sudo tee /etc/apt/sources.list.d/zabbly-incus-stable.list > /dev/null
                    sudo apt-get update -qq
                    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq incus
                fi
                ;;
            fedora|rhel|centos|rocky|almalinux)
                sudo dnf install -y -q incus
                ;;
            arch|manjaro|endeavouros)
                sudo pacman -S --noconfirm --needed incus
                ;;
            *)
                warn "unrecognised distro '$distro_id' — cannot auto-install incus"
                warn "  install incus manually then re-run this script, or set TAOS_SKIP_INCUS=1 to skip LXC enrollment"
                return 0
                ;;
        esac
    fi

    # ── 2. Add user to incus-admin group ───────────────────────────────
    # Skip group management when running as root (e.g. inside the worker LXC);
    # root can reach the incus socket directly without group membership.
    local sg_incus
    if [[ "$(id -u)" == "0" ]]; then
        log "running as root — incus-admin group not needed"
        sg_incus="bash -c"
    else
        if groups "$USER" 2>/dev/null | grep -qw incus-admin; then
            log "user already in incus-admin group"
        else
            log "adding $USER to incus-admin group"
            sudo usermod -aG incus-admin "$USER"
            log "  NOTE: group change takes effect on next login"
            log "  using sg to run remaining incus commands in this session"
        fi
        # Run incus commands via sg so the group membership is effective
        # within this script session (avoids the user needing to re-login).
        sg_incus="sg incus-admin -c"
    fi

    # ── 3. First-time minimal init ──────────────────────────────────────
    if $sg_incus "incus list" >/dev/null 2>&1; then
        log "incus daemon already initialised"
    else
        log "running incus admin init --minimal (first-time setup)"
        $sg_incus "incus admin init --minimal < /dev/null"
    fi

    # ── 4. Enable HTTPS listener on :8443 ──────────────────────────────
    local current_addr
    current_addr="$($sg_incus "incus config get core.https_address" 2>/dev/null || true)"
    if [[ "$current_addr" == ":8443" ]]; then
        log "incus HTTPS listener already set to :8443"
    else
        log "enabling incus HTTPS listener on :8443"
        $sg_incus "incus config set core.https_address :8443 < /dev/null"
    fi

    # ── 5. Generate a one-shot trust token ─────────────────────────────
    log "generating incus trust token for controller enrollment"
    local token_output
    token_output="$($sg_incus "incus config trust add controller-enroll < /dev/null" 2>&1)"
    # The token is the last non-empty line of the output
    local TOKEN
    TOKEN="$(echo "$token_output" | awk 'NF{last=$0} END{print last}')"
    if [[ -z "$TOKEN" ]]; then
        warn "failed to generate incus trust token — LXC enrollment skipped"
        warn "  to enroll manually: TOKEN=\$(incus config trust add controller-enroll 2>&1 | tail -1)"
        warn "  then: $INSTALL_DIR/.venv/bin/python -m tinyagentos.worker.enroll $CONTROLLER_URL \\"
        warn "      --name $WORKER_NAME --incus-url https://<LAN_IP>:8443 --token \"\$TOKEN\" \\"
        warn "      --state-dir $INSTALL_DIR/.taos-worker-state"
        return 0
    fi

    # ── 6. Detect LAN IP ───────────────────────────────────────────────
    # Prefer the source address that the kernel would use to reach the
    # controller, so we don't accidentally pick up docker0 / incusbr0 /
    # Tailscale addresses that the controller can't reach back on.
    local LAN_IP=""
    # Inside the worker LXC, the kernel's source address toward the controller
    # is the NAT'd incusbr0 IP, which the controller cannot reach. Phase 1
    # passes the bare host's reachable LAN IP as TAOS_ADVERTISE_IP (DNAT'd to
    # this LXC by setup_port_forward), so prefer it when present.
    if [[ -n "${TAOS_ADVERTISE_IP:-}" ]]; then
        LAN_IP="$TAOS_ADVERTISE_IP"
    fi
    local _ctrl_host
    _ctrl_host="$(printf '%s' "$CONTROLLER_URL" | sed 's|^[^/]*/*/||; s|[:/].*||')"
    if [[ -z "$LAN_IP" && -n "$_ctrl_host" ]] && command -v ip >/dev/null 2>&1; then
        LAN_IP="$(ip -4 route get "$_ctrl_host" 2>/dev/null \
            | awk '/src/{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"
    fi
    if [[ -z "$LAN_IP" ]]; then
        # Fallback 1: first token from hostname -I (may include bridge IPs)
        LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
    fi
    if [[ -z "$LAN_IP" ]]; then
        # Fallback 2: first non-loopback global IPv4
        LAN_IP="$(ip -4 addr show scope global 2>/dev/null \
            | awk '/inet /{print $2}' | head -1 | cut -d/ -f1)"
    fi
    if [[ -z "$LAN_IP" ]]; then
        warn "could not detect LAN IP — LXC enrollment skipped"
        warn "  to enroll manually: $INSTALL_DIR/.venv/bin/python -m tinyagentos.worker.enroll $CONTROLLER_URL \\"
        warn "      --name $WORKER_NAME --incus-url https://<LAN_IP>:8443 --token \"$TOKEN\" \\"
        warn "      --state-dir $INSTALL_DIR/.taos-worker-state"
        return 0
    fi

    log "LAN IP: $LAN_IP"

    # ── 7. Pair + register worker with controller ───────────────────────
    # Shared with the macOS path, which has no incus step to carry it (see
    # pair_worker above). The advertised URL is the DNAT'd bare-host address:
    # this code may be running inside the worker LXC, where the only locally
    # reachable address is the NAT'd incusbr0 IP.
    pair_worker "https://${LAN_IP}:8443" || return 1

    # ── 8. Enrol the worker's incus with the controller ─────────────────
    # The endpoint is HMAC-gated like register/heartbeat, so the request is
    # signed with the pairing key. Crypto lives in Python (tinyagentos.worker.enroll),
    # not shell. --state-dir matches the pairing step above so the key is found.
    log "enrolling incus remote with controller at $CONTROLLER_URL"
    if "$INSTALL_DIR/.venv/bin/python" -m tinyagentos.worker.enroll \
            "$CONTROLLER_URL" \
            --name "$WORKER_NAME" \
            --incus-url "https://${LAN_IP}:8443" \
            --token "$TOKEN" \
            --state-dir "$INSTALL_DIR/.taos-worker-state"; then
        log "incus remote enrolled successfully"
    else
        warn "incus enrollment failed (see message above)"
        warn "  to retry manually from inside the worker LXC:"
        warn "    TOKEN=\$(incus config trust add controller-enroll 2>&1 | tail -1)"
        warn "    $INSTALL_DIR/.venv/bin/python -m tinyagentos.worker.enroll $CONTROLLER_URL \\"
        warn "        --name $WORKER_NAME --incus-url https://$LAN_IP:8443 --token \"\$TOKEN\" \\"
        warn "        --state-dir $INSTALL_DIR/.taos-worker-state"
        warn "  set TAOS_SKIP_INCUS=1 to skip this block entirely on re-runs"
    fi
}

# --- repo clone + python runtime (shared: macOS legacy body + phase 2) -----
#
# Defined here, above the phase entry-points, so phase2_inside_lxc() (which
# runs inside the worker LXC and exits before the fall-through body) can reuse
# the exact same clone + venv logic the macOS / non-phased path uses.

clone_or_update_repo() {
    if [[ ! -d "$INSTALL_DIR/.git" ]]; then
        log "cloning $REPO into $INSTALL_DIR"
        mkdir -p "$(dirname "$INSTALL_DIR")"
        # If INSTALL_DIR already exists but isn't a git repo (e.g. a previous
        # partial install, or the in-place host prep that pre-created it), move
        # it aside so the clone can proceed. An EMPTY dir needs no move (git
        # clone accepts it). The move can fail when the dir is root-owned (the
        # in-place prep chowns it to root before the taos user exists), so fall
        # back to a sudo move there.
        if [[ -d "$INSTALL_DIR" ]] && [[ -n "$(ls -A "$INSTALL_DIR" 2>/dev/null)" ]]; then
            if ! mv "$INSTALL_DIR" "${INSTALL_DIR}.old.$(date +%s)" 2>/dev/null; then
                local sudo_cmd=""
                [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
                log "moving existing $INSTALL_DIR aside needs root; retrying with sudo"
                $sudo_cmd mv "$INSTALL_DIR" "${INSTALL_DIR}.old.$(date +%s)"
            fi
        fi
        git clone --depth 1 --branch "$BRANCH" "$REPO" "$INSTALL_DIR"
    else
        log "updating existing checkout"
        # A shallow single-branch fetch only moves FETCH_HEAD; it does not
        # create/update an origin/<branch> ref, so reset to FETCH_HEAD (the
        # just-fetched tip) rather than a remote-tracking name that may not
        # exist. This is what makes a re-run ("re-run to resume") idempotent.
        (cd "$INSTALL_DIR" && git fetch --depth 1 origin "$BRANCH" && git reset --hard FETCH_HEAD)
    fi
    cd "$INSTALL_DIR"
}

setup_python_venv() {
    cd "$INSTALL_DIR"
    if [[ ! -d .venv ]]; then
        log "creating venv"
        python3 -m venv .venv
    fi

    log "installing worker python deps into .venv"
    # Every package the worker code imports must be listed here
    # (tests/test_install_worker_venv_deps.py checks it).
    ./.venv/bin/pip install --quiet --upgrade pip
    ./.venv/bin/pip install --quiet \
        httpx \
        pydantic \
        psutil \
        fastapi \
        uvicorn \
        pyyaml \
        pillow \
        packaging \
        websockets \
        zeroconf \
        cryptography

    # libtorrent is optional (only used for model torrent mesh). It isn't on
    # PyPI as a wheel for most platforms — it ships as the distro's
    # libtorrent-rasterbar package. Try pip in case a wheel is available;
    # silently skip if not. Worker still functions without it.
    ./.venv/bin/pip install --quiet libtorrent 2>/dev/null || \
        warn "libtorrent python bindings not available — torrent model mesh disabled (worker still functional)"
}

# Install the worker daemon as a system service INSIDE the worker LXC, where
# we always run as root (so no sudo / no $USER gymnastics — unlike
# install_linux_systemd_system which targets the bare-host legacy path).
install_worker_service_root() {
    local unit="/etc/systemd/system/tinyagentos-worker.service"

    # Deploy helper so the controller can manage backends in the nested incus.
    local helper_src="$INSTALL_DIR/scripts/taos-deploy-helper.sh"
    if [[ -f "$helper_src" ]]; then
        cp "$helper_src" /usr/local/bin/taos-deploy-helper
        chmod 755 /usr/local/bin/taos-deploy-helper
        log "installed /usr/local/bin/taos-deploy-helper"
    else
        warn "deploy helper not found at $helper_src — remote backend deployment will not work"
    fi

    cat > "$unit" <<EOF
[Unit]
Description=TinyAgentOS Worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/.venv/bin/python -m tinyagentos.worker $CONTROLLER_URL --name $WORKER_NAME
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=TAOS_WORKER_STATE_DIR=$INSTALL_DIR/.taos-worker-state
Environment=TAOS_ADVERTISE_IP=${TAOS_ADVERTISE_IP:-}

[Install]
WantedBy=multi-user.target
EOF
    log "installed $unit (worker LXC system unit, runs as root)"
    systemctl daemon-reload
    systemctl enable tinyagentos-worker
    # restart (not just enable --now): on a re-run the service is already
    # active, and enable --now will not reload a rewritten unit — so a changed
    # ExecStart/Environment (e.g. TAOS_ADVERTISE_IP) would never take effect.
    systemctl restart tinyagentos-worker
    log "worker daemon running inside LXC as system service"
    log "logs: incus exec taos-worker -- journalctl -u tinyagentos-worker -f"
}

# --- phase 2: nested incus + bees + register (runs inside worker LXC) -----

phase2_inside_lxc() {
    log "phase 2: nested incus + bees + register"

    # 1. Nested incus + bees + worker runtime deps (the LXC is a fresh,
    #    minimal Ubuntu image, so python3/venv/git are not present yet).
    apt update -y
    apt install -y incus curl python3 python3-venv python3-pip git
    # bees is not packaged in Ubuntu 24.04; install if available, otherwise
    # the bees service setup below is skipped (TAOS_NO_DEDUP behaviour).
    local bees_installed=0
    if apt-get install -y bees 2>/dev/null; then
        bees_installed=1
    else
        warn "bees not available in apt — skipping btrfs deduplication daemon"
        warn "  to enable later: apt install bees && systemctl enable --now bees.service"
    fi

    # Gate init on the default storage pool existing, NOT on `incus list`
    # succeeding: `incus list` returns 0 even on a fresh daemon with no storage
    # pool and an empty default profile, which would skip init and leave the
    # nested incus unable to create agent containers ("No root device could be
    # found"). Match the pool name exactly, as create_btrfs_loopback does at the
    # host level: `--format=csv` still emits a header row on some incus builds,
    # so a bare `grep -q .` matches the header and wrongly skips init on a fresh
    # daemon. `incus admin init --minimal` creates a pool named `default`.
    if incus storage list --format=csv 2>/dev/null | awk -F',' '{print $1}' | grep -q '^default$'; then
        log "nested incus already initialised"
    else
        incus admin init --minimal < /dev/null
    fi

    # 2. bees systemd unit (default-on; opt-out via TAOS_NO_DEDUP or unavailable)
    if [[ -z "${TAOS_NO_DEDUP:-}" && "$bees_installed" == "1" ]]; then
        # bees needs UUID of the storage pool's btrfs filesystem.
        # The nested incus default pool is at /var/lib/incus/storage-pools/default.
        local pool_uuid
        pool_uuid="$(blkid -s UUID -o value /var/lib/incus/storage-pools/default 2>/dev/null || echo default)"
        mkdir -p /etc/bees /var/lib/bees
        cat > /etc/bees/${pool_uuid}.conf <<EOF
DB_SIZE=33554432
WORKAROUND_BTRFS_SEND=1
EOF
        cat > /etc/systemd/system/bees.service <<'BEESEOF'
[Unit]
Description=bees - btrfs deduplication daemon
After=multi-user.target

[Service]
Type=simple
ExecStart=/usr/bin/bees /var/lib/incus/storage-pools/default
Restart=on-failure
Nice=19
IOSchedulingClass=idle
CPUWeight=10

[Install]
WantedBy=multi-user.target
BEESEOF
        systemctl daemon-reload
        systemctl enable --now bees.service || warn "bees enable failed (ok if storage not ready yet)"
    elif [[ -n "${TAOS_NO_DEDUP:-}" ]]; then
        log "TAOS_NO_DEDUP set; skipping bees"
    fi

    # 3. Determine host LAN IP (the bare host's IP, used for registration).
    #    The worker LXC sees its enclosing host via the gateway address on
    #    incusbr0 (typically the .1 of the bridge subnet). We use that as the
    #    host_lan_ip — it's how the controller's port-forward reaches us.
    local host_lan_ip
    host_lan_ip="$(ip route show default 2>/dev/null | awk '/via/ {print $3; exit}')"
    if [[ -z "$host_lan_ip" ]]; then
        host_lan_ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
    fi
    export TAOS_HOST_LAN_IP="$host_lan_ip"

    # 4. Clone the repo + build the python venv INSIDE the LXC. The shared
    #    clone/venv block at the foot of this script only runs on the macOS /
    #    non-phased path, so the worker-LXC phase needs its own runtime: both
    #    pairing (install_and_enroll_incus, below) and the worker daemon
    #    invoke $INSTALL_DIR/.venv/bin/python.
    clone_or_update_repo
    setup_python_venv

    # 5. Register with controller (reuse existing function from the rest of
    #    install-worker.sh; it does POST /api/cluster/workers + /incus-enroll).
    install_and_enroll_incus

    # 6. Install + start the worker daemon as a system service inside the LXC.
    install_worker_service_root
}

# --- in-place host setup --------------------------------------------------
# TAOS_WORKER_MODE=in-place: touch nothing in incus. Existing pools and
# containers stay as they are; only the install + state dirs are prepared.

# The state dir holds the worker signing key and is owned by taos. Before the
# installer touches it: its parent must be root-owned (else taos, or whoever owns
# the parent, could swap the state dir for a symlink after this check and the
# root chmod/chown below would follow it), it must not be a symlink, and a
# populated dir that taos does not own belongs to something else and is never
# taken over. Installs from before this check left the worker root owned by
# taos; it goes back to root first.
check_state_dir_on_disk() {
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    local dir="$WORKER_STATE_DIR" parent
    parent="$(dirname "$dir")"
    if [[ "$parent" == "/var/lib/taos-cluster-worker" && -d "$parent" && ! -L "$parent" ]]; then
        $sudo_cmd chown root:root "$parent"
        $sudo_cmd chmod 755 "$parent"
    fi
    [[ -L "$dir" ]] && die "state dir $dir is a symlink; refusing"
    if [[ -d "$dir" && "$(stat -c %U "$dir")" != "taos" ]] \
        && [[ -n "$($sudo_cmd find "$dir" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
        die "state dir $dir already holds files not owned by taos; refusing to take it over"
    fi
    [[ -L "$parent" ]] && die "the state dir's parent $parent is a symlink; refusing"
    if [[ -e "$parent" && "$(stat -c %u "$parent")" != "0" ]]; then
        die "the state dir's parent $parent is not owned by root; refusing"
    fi
    # Every existing ancestor must be root-owned and closed to group/other
    # writes, or another account could swap a path component between this
    # check and the root chmod/chown in ensure_taos_user.
    local a="$parent" mode
    while :; do
        [[ -L "$a" ]] && die "$a (above the state dir) is a symlink; refusing"
        if [[ -e "$a" ]]; then
            [[ "$(stat -c %u "$a")" == "0" ]] || die "$a (above the state dir) is not owned by root; refusing"
            mode="$(stat -L -c %a "$a")"
            (( 8#$mode & 8#022 )) && die "other users can write $a (above the state dir); refusing"
        fi
        [[ "$a" == "/" ]] && break
        a="$(dirname "$a")"
    done
    return 0
}

# A checkout at INSTALL_DIR that another service uses (a taOS server on the
# same host, its firewall or quota units) is never handed to taos: those units
# run its files as root. Only the worker's own unit may point at it.
check_install_dir_not_shared() {
    [[ -d "$INSTALL_DIR" && -n "$(ls -A "$INSTALL_DIR" 2>/dev/null)" ]] || return 0
    local dirs="${TAOS_SYSTEMD_UNIT_DIRS:-/etc/systemd/system /lib/systemd/system /usr/lib/systemd/system}"
    local sudo_cmd="" canon cands resolved users d
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    canon="$(readlink -f "$INSTALL_DIR")"
    [[ -n "$canon" ]] || die "could not resolve $INSTALL_DIR"
    # Read every unit as root; a unit that cannot be read is not proof that
    # the checkout is unshared, so any read error refuses the install.
    local -a have=()
    for d in $dirs; do
        [[ -e "$d" ]] || continue
        $sudo_cmd test -r "$d" || die "could not read $d to check who uses $INSTALL_DIR; refusing"
        have+=("$d")
    done
    (( ${#have[@]} )) || return 0
    # For each unit (not the worker's own), every '/' in a word starts a path
    # that runs to the end of the word, and every folder along it is a
    # candidate. So systemd prefixes (-/, +/, !/, @/, |/), PATH lists and '='
    # or ':' inside a folder name are all seen; a stray match only refuses
    # (fails closed). A word ends at whitespace, quotes and ';'. This is a
    # best-effort scan of unit files in the folders above: it does not see
    # /run, user units or cron.
    cands="$($sudo_cmd find -L "${have[@]}" -type f ! -path '*tinyagentos-worker.service*' -print0 2>/dev/null \
        | xargs -0 -r $sudo_cmd awk '
            {
                n = split($0, w, /[[:space:]"'"'"';]+/)
                for (k = 1; k <= n; k++) {
                    s = w[k]
                    for (i = 1; i <= length(s); i++) {
                        if (substr(s, i, 1) != "/") continue
                        c = substr(s, i)
                        for (e = 2; e <= length(c); e++)
                            if (substr(c, e, 1) == "/") print FILENAME "\t" substr(c, 1, e - 1)
                        print FILENAME "\t" c
                    }
                }
            }')" \
        || die "could not read every systemd unit to check who uses $INSTALL_DIR; refusing"
    [[ -n "$cands" ]] || return 0
    # Resolve every candidate through its symlinks in one call, in order, and
    # name each unit with a candidate that is the checkout or inside it.
    resolved="$(printf '%s\n' "$cands" | cut -f2- | xargs -d '\n' readlink -m -- 2>/dev/null)" \
        || die "could not resolve the paths in the systemd units to check who uses $INSTALL_DIR; refusing"
    [[ "$(printf '%s\n' "$cands" | wc -l)" == "$(printf '%s\n' "$resolved" | wc -l)" ]] \
        || die "could not resolve every path in the systemd units to check who uses $INSTALL_DIR; refusing"
    users="$(paste -d '\t' <(printf '%s\n' "$cands" | cut -f1) <(printf '%s\n' "$resolved") \
        | awk -F '\t' -v c="$canon" '$2 == c || index($2, c "/") == 1 { print $1 }' \
        | xargs -r -n1 basename | sort -u | tr '\n' ' ')"
    if [[ -n "$users" ]]; then
        die "$INSTALL_DIR is used by other services: ${users% }; set TAOS_INSTALL_DIR to a folder of its own for the worker"
    fi
    return 0
}

# A re-run stops the worker before reclaiming the tree and starts it again at
# the very end. If a step in between fails, say so: the worker stays stopped
# until a re-run succeeds. A finished install sets IN_PLACE_DONE and is silent.
in_place_exit_warning() {
    if [[ "${IN_PLACE_UNIT_STOPPED:-0}" == "1" && "${IN_PLACE_DONE:-0}" != "1" ]]; then
        warn "the install stopped early and tinyagentos-worker is still stopped;"
        warn "fix the error above and re-run install-worker.sh to start it again"
    fi
}

in_place_host_setup() {
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    have_root_or_sudo || die "in-place mode needs root or passwordless sudo to create the taos user and its service"

    if command -v incus >/dev/null 2>&1 \
        && [[ -n "$(incus storage list --format=csv 2>/dev/null)" ]]; then
        log "incus already initialised: leaving existing pools and containers alone"
    fi

    # Re-run (fix round item 6, round 2): if the worker unit is already installed
    # and running, stop it BEFORE reclaiming INSTALL_DIR, so the daemon is not
    # running out of a tree we are about to git-reset / chown. Record that the
    # stop actually ran (IN_PLACE_UNIT_STOPPED) so install_linux_systemd_in_place
    # restarts ONLY in that case - a fresh install has no prior stop and must not
    # be restarted.
    IN_PLACE_UNIT_STOPPED=0
    if [[ -f "$WORKER_UNIT_PATH" ]] && $sudo_cmd systemctl is-active --quiet tinyagentos-worker 2>/dev/null; then
        log "stopping tinyagentos-worker before reclaiming $INSTALL_DIR (re-run)"
        $sudo_cmd systemctl stop tinyagentos-worker 2>/dev/null || true
        IN_PLACE_UNIT_STOPPED=1
        trap in_place_exit_warning EXIT
    fi

    # The installing user clones + builds the venv; ensure_taos_user hands the
    # tree to taos afterwards. Reclaim it first so a re-run can git-update.
    check_state_dir_on_disk
    check_install_dir_not_shared
    $sudo_cmd mkdir -p "$INSTALL_DIR" "$WORKER_STATE_DIR"
    $sudo_cmd chown -R "$(id -un)" "$INSTALL_DIR"
}

# --- phase 1 entry-point --------------------------------------------------
# On a bare host (PHASE=host, Linux only) run host prep and exit (lxc mode),
# or prepare the in-place dirs and fall through (in-place mode).
# Phase 2 (inside the worker LXC) falls through to the rest of the script.

dispatch_phase() {
    if [[ "$os_name" == "Linux" && "$PHASE" == "host" ]]; then
        if [[ "$WORKER_MODE" == "in-place" ]]; then
            in_place_host_setup
            return 0
        fi
        phase1_host_prep
        setup_port_forward
        reexec_into_worker_lxc
        log "install complete (phase 1 + phase 2)"
        exit 0
    fi

    if [[ "$os_name" == "Linux" && "$PHASE" == "inside" ]]; then
        phase2_inside_lxc
        log "phase 2 complete; worker LXC registered with controller"
        exit 0
    fi
    return 0
}

dispatch_phase

# --- system dependencies --------------------------------------------------

ensure_linux_deps() {
    if command -v apt-get >/dev/null 2>&1; then
        log "installing apt deps (python3, venv, git, curl, libtorrent)"
        sudo apt-get update -qq
        sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
            python3 python3-venv python3-pip git curl ca-certificates \
            libtorrent-rasterbar-dev libboost-python-dev
    elif command -v dnf >/dev/null 2>&1; then
        log "installing dnf deps (python3, git, curl, libtorrent)"
        # Fedora 42+ dropped libtorrent-rasterbar-devel from the default
        # repos. Torrent is optional for the worker (only used for model
        # distribution) so we install it with --skip-unavailable and
        # fall back to the core deps on failure.
        sudo dnf install -y -q --skip-unavailable python3 python3-pip python3-virtualenv git curl \
            libtorrent-rasterbar-devel boost-python3-devel || \
        sudo dnf install -y -q python3 python3-pip python3-virtualenv git curl
    elif command -v pacman >/dev/null 2>&1; then
        log "installing pacman deps"
        sudo pacman -Sy --noconfirm --needed python python-pip git curl \
            libtorrent-rasterbar boost
    elif command -v apk >/dev/null 2>&1; then
        log "installing apk deps"
        sudo apk add --no-cache python3 py3-pip git curl libtorrent-rasterbar
    else
        warn "unrecognised package manager — assuming python3/git/curl/libtorrent already present"
    fi
}

ensure_macos_deps() {
    if ! command -v python3 >/dev/null 2>&1; then
        if command -v brew >/dev/null 2>&1; then
            log "installing brew python"
            brew install python git
        else
            die "python3 not found and homebrew missing. install from https://brew.sh first"
        fi
    fi
    if ! command -v git >/dev/null 2>&1; then
        die "git not found"
    fi
    # libtorrent for the model torrent mesh — brew ships it as
    # libtorrent-rasterbar with python bindings.
    if command -v brew >/dev/null 2>&1; then
        if ! brew list libtorrent-rasterbar >/dev/null 2>&1; then
            log "installing libtorrent-rasterbar via brew"
            brew install libtorrent-rasterbar || warn "brew install libtorrent-rasterbar failed — torrent path will be unavailable"
        fi
    fi
}

# --- macOS accelerator detection (Apple Silicon → gpu-metal) ---------------
#
# docs/design/resource-scheduler.md defines the cross-platform resource
# classes. For macOS those are:
#
#   gpu-metal       Apple Silicon M1-M5: MLX, llama.cpp Metal, Core ML.
#                   Concurrency 1 (unified memory).
#   cpu-inference   Everything: the Intel Mac fallback.
#
# The detected class is exported as TAOS_WORKER_RESOURCES so the worker
# daemon (tinyagentos/worker/agent.py) advertises it at registration and on
# every heartbeat, and baked into the launchd plist so the registration
# survives a re-login. Detection is advisory: a probe that fails degrades to
# the CPU-only fallback rather than failing the install.
TAOS_MACOS_RESOURCE=""

# Apple Silicon always exposes Metal, but a VM or a trimmed image can report
# arm64 without an accelerator, so verify instead of assuming.
# TAOS_FORCE_METAL=1 short-circuits the probe for bench boxes.
#
# The match is anchored on the affirmative value: system_profiler reports
# "Metal Support: Unsupported" for a GPU it cannot drive, and a bare
# `grep -i metal` would read that as support.
macos_metal_available() {
    if [[ -n "${TAOS_FORCE_METAL:-}" ]]; then
        return 0
    fi
    if ! command -v system_profiler >/dev/null 2>&1; then
        # Without system_profiler there is no way to tell a Metal GPU from an
        # arm64 VM that has none (hw.optional.arm64 only reports the CPU
        # architecture), so refuse to assume: fall back to CPU and let the
        # operator force the branch with TAOS_FORCE_METAL=1.
        warn "system_profiler not found: cannot verify Metal support"
        return 1
    fi
    system_profiler SPDisplaysDataType 2>/dev/null | grep -qiE 'Metal Support:[[:space:]]+Metal([[:space:]]+[0-9]+)?[[:space:]]*$'
}

macos_mlx_available() {
    command -v python3 >/dev/null 2>&1 || return 1
    python3 -c 'import mlx.core' >/dev/null 2>&1
}

detect_macos_accelerator() {
    local mach
    mach="$(uname -m)"
    if [[ "$mach" == "arm64" ]] && macos_metal_available; then
        TAOS_MACOS_RESOURCE="gpu-metal"
        log "accelerator: Apple Silicon ($mach): Metal available"
        if macos_mlx_available; then
            log "  MLX runtime detected: GPU inference via MLX is available"
        else
            warn "MLX runtime not found on this python; install it for GPU inference:"
            warn "  $INSTALL_DIR/.venv/bin/pip install mlx-lm"
            warn "  (llama.cpp Metal and Core ML still work without it)"
        fi
        log "resource registration: gpu-metal (1 concurrent, unified memory) + cpu-inference"
    else
        TAOS_MACOS_RESOURCE="cpu-inference"
        if [[ "$mach" == "arm64" ]]; then
            warn "accelerator: arm64 without a Metal-capable GPU (VM?): using the CPU-only fallback"
        else
            log "accelerator: Intel Mac ($mach): no Metal GPU in the resource contract"
        fi
        log "resource registration: cpu-inference (CPU-only fallback)"
    fi
    # Unioned by the worker with its own live backend probe, so a stopped or
    # not-yet-installed backend does not drop the class from the cluster view.
    # An explicit TAOS_WORKER_RESOURCES wins: it is the documented override.
    if [[ -n "${TAOS_WORKER_RESOURCES:-}" ]]; then
        log "TAOS_WORKER_RESOURCES set explicitly, keeping: $TAOS_WORKER_RESOURCES"
    elif [[ "$TAOS_MACOS_RESOURCE" == "cpu-inference" ]]; then
        export TAOS_WORKER_RESOURCES="cpu-inference"
    else
        export TAOS_WORKER_RESOURCES="${TAOS_MACOS_RESOURCE},cpu-inference"
    fi
}

case "$os_name" in
    Linux) ensure_linux_deps ;;
    Darwin) ensure_macos_deps; detect_macos_accelerator ;;
    *) die "unsupported OS: $os_name" ;;
esac

chain_hailo_installer() {
    local hailo_script="$1"
    if TAOS_HAILO_SETUP=1 sudo -E bash "$hailo_script" --yes; then
        :
    else
        local rc=$?
        if (( rc == 3 )); then
            warn "install-hailo.sh refused: pre-existing hailo-ollama on :8000; taOS backend not installed on 7836"
            warn "  continuing worker install anyway"
        else
            warn "install-hailo.sh failed - continuing worker install anyway"
        fi
    fi
}

# --- accelerator detection (advisory only — never auto-installs drivers) ----
#
# We never apt/dnf/pacman a GPU driver: most boxes don't have an
# accelerator at all (Apple Silicon, Intel iGPU, ARM SBCs), and the
# ones that do typically already have the right driver from the OS
# vendor. Touching the kernel-module + DKMS stack on someone else's
# box without consent is rude.
#
# What we do instead: detect what's physically present, then surface
# clear advice if the hardware is on the bus but the driver isn't
# loaded so the worker can use it. The user runs the install command
# themselves.
#
# Exception (tsk-l2zvka, owner's rule): on Debian, an NVIDIA card on the
# bus with the module unloaded gets the driver installed BY the installer
# (licence acceptance recorded, Secure Boot refused, reboot only when
# allowed). Every other distro keeps the printed advice.

# --- NVIDIA driver install (Debian only, tsk-l2zvka) ------------------------

# Licence acceptance log: one JSON line per acceptance. Overridable so the
# tests redirect it (the production path is a root-owned system location).
TAOS_LICENCE_LOG="${TAOS_LICENCE_LOG:-/var/lib/tinyagentos-worker/licences.jsonl}"

_os_release_value() {
    # Value of KEY in an os-release file (TEST seam: TAOS_OS_RELEASE).
    local key="$1" file="${TAOS_OS_RELEASE:-/etc/os-release}"
    [[ -r "$file" ]] || return 0
    sed -n "s/^${key}=\"\{0,1\}\([^\"]*\)\"\{0,1\}$/\1/p" "$file" | head -n 1
}

_os_release_is_debian() {
    local id
    id="$(_os_release_value ID)"
    [[ "$id" == "debian" ]]
}

# Ensure contrib non-free non-free-firmware are enabled for the main Debian
# source (the proprietary driver lives in non-free). Handles the deb822
# /etc/apt/sources.list.d/debian.sources form and the classic
# /etc/apt/sources.list form; keeps a .bak of each edited file and is
# idempotent: no change when the components are already present. Both file
# paths are variables (TEST seam). Top-level helpers (not closures) so the
# extractor-based tests can pull them out.
# True when LINE holds WORD as a whole whitespace-separated word. A regex
# word boundary is not enough: "\bnon-free\b" matches inside
# "non-free-firmware" (the Debian installer default), so non-free would never
# be added.
_line_has_word() {
    local padded=" ${1//[[:space:]]/ } "
    [[ "$padded" == *" $2 "* ]]
}

_ensure_components_in_deb822() {
    local file="$1"
    [[ -f "$file" ]] || return 0
    local want="contrib non-free non-free-firmware"
    # debian.sources holds the main Debian stanza; append the missing
    # components to its Components: line(s). Modify in memory and write only
    # when something actually changed (idempotent: no rewrite, no stray .bak).
    local line out="" changed=0 comp=""
    while IFS= read -r line || [[ -n "$line" ]]; do
        if [[ "$line" == Components:* ]]; then
            for comp in $want; do
                if ! _line_has_word "$line" "$comp"; then
                    line="${line} ${comp}"
                    changed=1
                fi
            done
        fi
        out+="$line"$'\n'
    done < "$file"
    (( changed )) || return 0
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    $sudo_cmd cp -p "$file" "$file.bak" || { warn "could not back up $file"; return 1; }
    printf '%s' "$out" | $sudo_cmd tee "$file" >/dev/null || { warn "could not write $file"; return 1; }
    log "apt components updated in $file: $want"
}

_ensure_components_in_sources_list() {
    local file="$1"
    [[ -f "$file" ]] || return 0
    local want="contrib non-free non-free-firmware"
    # Only touch real (non-comment) deb lines pointing at a debian mirror.
    if ! grep -Eq "^[[:space:]]*deb[[:space:]].*debian" "$file"; then
        return 0
    fi
    # Modify in memory; write only when a deb line actually gained a component
    # (a component named in a comment must not count as present).
    local line tmpf changed=0 comp=""
    tmpf="$(mktemp)"
    while IFS= read -r line || [[ -n "$line" ]]; do
        if [[ "$line" =~ ^[[:space:]]*deb[[:space:]] && "$line" == *debian* ]]; then
            for comp in $want; do
                if ! _line_has_word "$line" "$comp"; then
                    line="${line} ${comp}"
                    changed=1
                fi
            done
        fi
        printf '%s\n' "$line" >> "$tmpf"
    done < "$file"
    local rc=0
    if (( changed )); then
        local sudo_cmd=""
        [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
        if $sudo_cmd cp -p "$file" "$file.bak" && $sudo_cmd tee "$file" < "$tmpf" >/dev/null; then
            log "apt components updated in $file: $want"
        else
            warn "could not write $file"
            rc=1
        fi
    fi
    rm -f "$tmpf"
    return "$rc"
}

_ensure_nvidia_apt_components() {
    _ensure_components_in_deb822 "${TAOS_SOURCES_DEB822:-/etc/apt/sources.list.d/debian.sources}" || return 1
    _ensure_components_in_sources_list "${TAOS_SOURCES_LIST:-/etc/apt/sources.list}" || return 1
}

# Prints enabled, disabled or unknown. mokutil answers first when it is
# installed; otherwise the SecureBoot EFI variable decides (4 attribute bytes,
# then the value byte). No EFI folder means a legacy BIOS boot: no Secure Boot.
# TAOS_EFI_DIR is a test seam for /sys/firmware/efi.
_secure_boot_state() {
    local sb efi var byte
    if command -v mokutil >/dev/null 2>&1; then
        sb="$(mokutil --sb-state 2>/dev/null || true)"
        if [[ "$sb" == *"SecureBoot enabled"* ]]; then echo enabled; return 0; fi
        if [[ "$sb" == *"SecureBoot disabled"* || "$sb" == *"doesn't support Secure Boot"* ]]; then
            echo disabled; return 0
        fi
    fi
    efi="${TAOS_EFI_DIR:-/sys/firmware/efi}"
    if [[ ! -d "$efi" ]]; then echo disabled; return 0; fi
    var="$efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
    byte="$(od -An -tu1 -j4 -N1 "$var" 2>/dev/null | tr -d '[:space:]')"
    case "$byte" in
        1) echo enabled ;;
        0) echo disabled ;;
        *) echo unknown ;;
    esac
}

# Install the NVIDIA proprietary driver on Debian (tsk-l2zvka). Called from
# the NVIDIA branch of detect_and_advise_accelerators when a card is on the
# bus but the module is not loaded. Returns 0 in every outcome (the worker
# still installs on CPU); sets TAOS_NVIDIA_DRIVER_INSTALLED=1 and
# TAOS_NVIDIA_REBOOT_PENDING=1 when the driver went in and a reboot is
# allowed (the reboot itself runs at the very end of the install, after the
# service unit is in place).
install_nvidia_driver_debian() {
    TAOS_NVIDIA_DRIVER_INSTALLED=0
    TAOS_NVIDIA_REBOOT_PENDING=0

    if ! _os_release_is_debian; then
        # Other distros keep today's printed advice (this function is the
        # Debian installer; the advice path is the old behaviour).
        _advise_nvidia_driver_unloaded
        return 0
    fi

    # 1. Secure Boot: the driver needs a signed module. Refuse, keep the
    #    printed advice. An EFI machine whose state cannot be read is
    #    refused too: nothing on the host changes on a guess.
    local sb
    sb="$(_secure_boot_state)"
    if [[ "$sb" != "disabled" ]]; then
        if [[ "$sb" == "enabled" ]]; then
            warn "Secure Boot is enabled: the NVIDIA driver needs a signed kernel module"
        else
            warn "could not read the Secure Boot state (no mokutil answer, no readable EFI variable): not installing the NVIDIA driver"
        fi
        warn "  enroll a MOK / sign the module first, then re-run this installer"
        warn "  advice (as today): sudo apt install nvidia-driver firmware-misc-nonfree && sudo reboot"
        return 0
    fi

    # 1. Licence first: proprietary driver, never bundled, fetched on first use.
    #    Interactive: show the URL and ask y/N. Non-interactive: proceed only
    #    with TAOS_ACCEPT_NVIDIA_LICENCE=1.
    local accept="${TAOS_ACCEPT_NVIDIA_LICENCE:-}"
    if [[ "$accept" != "1" && "$accept" != "true" ]]; then
        if [[ -t 0 ]]; then
            log "The NVIDIA driver is proprietary. Licence: https://www.nvidia.com/en-us/drivers/nvidia-license/"
            printf 'Accept the NVIDIA driver licence and install it? [y/N] ' >&2
            local answer=""
            read -r answer || answer=""
            if [[ "$answer" != "y" && "$answer" != "Y" ]]; then
                warn "licence not accepted: skipping the NVIDIA driver install"
                warn "  advice: sudo apt install nvidia-driver firmware-misc-nonfree && sudo reboot"
                return 0
            fi
        else
            warn "TAOS_ACCEPT_NVIDIA_LICENCE is not set: skipping the NVIDIA driver install"
            warn "  the driver is proprietary: https://www.nvidia.com/en-us/drivers/nvidia-license/"
            warn "  advice: sudo apt install nvidia-driver firmware-misc-nonfree && sudo reboot"
            return 0
        fi
    fi

    # 2. Apt components (non-free holds the driver), then a fresh package
    #    list, then the candidate version for the licence record. Nothing on
    #    the host changes before the licence is accepted.
    if ! _ensure_nvidia_apt_components; then
        warn "could not enable the non-free apt components; skipping the NVIDIA driver install"
        _advise_nvidia_driver_unloaded
        return 0
    fi
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    # apt-get update before reading the candidate: on a fresh host apt-cache
    # reports (none) until the non-free lists are fetched. On failure: warn
    # and return 0 (the worker still installs on CPU).
    local out
    if ! out="$($sudo_cmd apt-get update -qq 2>&1)"; then
        warn "apt-get update failed; skipping the NVIDIA driver install"
        warn "$(printf '%s\n' "$out" | tail -n 5)"
        return 0
    fi
    local candidate=""
    if command -v apt-cache >/dev/null 2>&1; then
        candidate="$(apt-cache policy nvidia-driver 2>/dev/null \
            | sed -n 's/^[[:space:]]*Candidate:[[:space:]]*//p' | head -n 1)"
    fi
    [[ "$candidate" == "(none)" ]] && candidate=""

    # Record the acceptance (who, licence + version, when). TAOS_LICENCE_-
    # ACCEPTED_BY names an owner who accepted on another channel. The record
    # must exist before the driver goes in: no record, no install. The name is
    # reduced to plain characters so it cannot break the JSON line.
    local who="${TAOS_LICENCE_ACCEPTED_BY:-${SUDO_USER:-${USER:-$(id -un 2>/dev/null || echo unknown)}}}"
    who="$(printf '%s' "$who" | tr -cd 'A-Za-z0-9._@ -')"
    local via_field=""
    [[ -n "${TAOS_LICENCE_ACCEPTED_BY:-}" ]] && via_field=',"via":"owner-order"'
    local ts host
    ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    host="$(hostname -s 2>/dev/null || echo unknown)"
    local logdir
    logdir="$(dirname "$TAOS_LICENCE_LOG")"
    if $sudo_cmd mkdir -p "$logdir" 2>/dev/null && \
       printf '{"ts":"%s","who":"%s","licence":"nvidia-proprietary","version":"%s","host":"%s"%s}\n' \
           "$ts" "$who" "${candidate:-unknown}" "$host" "$via_field" \
           | $sudo_cmd tee -a "$TAOS_LICENCE_LOG" >/dev/null 2>&1; then
        log "licence acceptance recorded: $who accepted nvidia-proprietary ${candidate:-unknown} -> $TAOS_LICENCE_LOG"
    else
        warn "could not write the licence record to $TAOS_LICENCE_LOG: skipping the NVIDIA driver install"
        warn "  advice: sudo apt install nvidia-driver firmware-misc-nonfree && sudo reboot"
        return 0
    fi

    local pkgs="nvidia-driver firmware-misc-nonfree"
    local krel
    krel="$(uname -r 2>/dev/null || true)"
    [[ -n "$krel" ]] && pkgs="linux-headers-$krel $pkgs"
    if ! out="$($sudo_cmd env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $pkgs 2>&1)"; then
        warn "apt-get install of the NVIDIA driver failed; the worker will run on CPU"
        warn "$(printf '%s\n' "$out" | tail -n 8)"
        return 0
    fi

    TAOS_NVIDIA_DRIVER_INSTALLED=1
    log "NVIDIA driver installed: a reboot is needed to load it"

    # 5. Reboot only when allowed: TAOS_ALLOW_REBOOT=1, or an interactive
    #    y/N yes. The actual reboot runs at the very end of the install (the
    #    service unit must be in place first), via reboot_for_nvidia_if_pending.
    if [[ "${TAOS_ALLOW_REBOOT:-}" == "1" || "${TAOS_ALLOW_REBOOT:-}" == "true" ]]; then
        TAOS_NVIDIA_REBOOT_PENDING=1
        log "the machine reboots at the end of this install to load the NVIDIA driver (TAOS_ALLOW_REBOOT=1)"
    elif [[ -t 0 ]]; then
        printf 'Reboot now to load the NVIDIA driver? [y/N] ' >&2
        local answer=""
        read -r answer || answer=""
        if [[ "$answer" == "y" || "$answer" == "Y" ]]; then
            TAOS_NVIDIA_REBOOT_PENDING=1
            log "the machine reboots at the end of this install to load the NVIDIA driver"
        else
            warn "reboot this machine to load the driver; nothing else to do"
        fi
    else
        warn "reboot this machine to load the driver; nothing else to do"
    fi
    return 0
}

# Today's printed advice for an NVIDIA card on the bus with the module
# unloaded, by distro. Kept byte-identical to the pre-tsk-l2zvka advice and
# extracted so the non-Debian path (and the Debian skip paths) stay testable
# without running the whole detector on a host that may have a driver loaded.
_advise_nvidia_driver_unloaded() {
    if command -v apt-get >/dev/null 2>&1; then
        warn "  Debian / Ubuntu: sudo apt install nvidia-driver firmware-misc-nonfree && sudo reboot"
    elif command -v dnf >/dev/null 2>&1; then
        warn "  Fedora: enable RPM Fusion, then sudo dnf install akmod-nvidia xorg-x11-drv-nvidia-cuda && sudo reboot"
    elif command -v pacman >/dev/null 2>&1; then
        warn "  Arch: sudo pacman -S nvidia nvidia-utils && sudo reboot"
    else
        warn "  see your distro's NVIDIA driver documentation"
    fi
}

# Run at the very end of the install (after the service unit is in place):
# actually reboot when a driver install left a reboot pending. The worker
# service is enabled and restarts at boot, so its heartbeat re-probes the GPU
# after the reboot; no resume unit is needed. Never run a script from a home
# folder as root at boot.
reboot_for_nvidia_if_pending() {
    if [[ "${TAOS_NVIDIA_DRIVER_INSTALLED:-0}" == "1" && "${TAOS_NVIDIA_REBOOT_PENDING:-0}" == "1" ]]; then
        local sudo_cmd=""
        [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
        log "rebooting now to load the NVIDIA driver"
        $sudo_cmd systemctl reboot || warn "could not trigger the reboot; run: sudo systemctl reboot"
    fi
}

detect_and_advise_accelerators() {
    [[ "$os_name" != "Linux" ]] && return 0  # macOS detection lives elsewhere

    local found_any=0

    # ── NVIDIA ───────────────────────────────────────────────────────
    local nv_devices=0 nv_driver=0 nv_userspace=0
    [[ -e /dev/nvidia0 ]] && nv_devices=1
    [[ -d /proc/driver/nvidia ]] && nv_driver=1
    command -v nvidia-smi >/dev/null 2>&1 && nv_userspace=1

    local nv_on_bus=0
    if command -v lspci >/dev/null 2>&1; then
        if lspci 2>/dev/null | grep -qi "NVIDIA Corporation"; then
            nv_on_bus=1
        fi
    fi

    if (( nv_devices || nv_driver || nv_on_bus )); then
        found_any=1
        if (( nv_driver && nv_devices )); then
            log "nvidia: kernel module loaded + device nodes present (CUDA / Vulkan available)"
            if (( ! nv_userspace )); then
                # Driver is loaded but the userspace utils (nvidia-smi)
                # aren't installed. nvidia-utils is a thin userspace
                # wrapper that talks to an already-loaded driver — it
                # never touches the kernel module or DKMS, so installing
                # it is safe even though we have a 'never auto-install
                # nvidia-driver' rule. Without it, the worker falls back
                # to a known-cards lookup table for VRAM reporting,
                # which is approximate.
                local nv_driver_branch=""
                if [[ -r /proc/driver/nvidia/version ]]; then
                    # Match the dotted version like "580.126.18" anywhere
                    # in the line and grab the major (branch) component.
                    # The previous [^0-9]* pattern matched "86" out of
                    # "x86_64" which always appears before the real
                    # version on the NVRM line. The dotted-version
                    # anchor is unambiguous.
                    nv_driver_branch="$(grep -oP '\b\d+(?=\.\d+\.\d+)' /proc/driver/nvidia/version 2>/dev/null | head -1)"
                fi
                if command -v apt-get >/dev/null 2>&1 && [[ -n "$nv_driver_branch" ]]; then
                    log "installing nvidia-utils-$nv_driver_branch (matches loaded driver branch — safe userspace only)"
                    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "nvidia-utils-$nv_driver_branch" 2>/dev/null \
                        || warn "apt could not find nvidia-utils-$nv_driver_branch — VRAM will use the lookup table fallback"
                elif command -v dnf >/dev/null 2>&1; then
                    log "installing xorg-x11-drv-nvidia-cuda (provides nvidia-smi)"
                    sudo dnf install -y -q xorg-x11-drv-nvidia-cuda 2>/dev/null \
                        || warn "dnf could not install nvidia userspace — VRAM will use the lookup table fallback"
                elif command -v pacman >/dev/null 2>&1; then
                    log "installing nvidia-utils"
                    sudo pacman -S --noconfirm --needed nvidia-utils 2>/dev/null \
                        || warn "pacman could not install nvidia-utils — VRAM will use the lookup table fallback"
                else
                    warn "nvidia-smi is not installed and no compatible package manager found"
                    warn "  VRAM will be reported from the known-cards lookup table"
                fi
            fi
        elif (( nv_on_bus )); then
            warn "NVIDIA GPU detected on the PCIe bus but the kernel module is not loaded"
            warn "  the worker will not be able to use it until the driver is installed"
            # tsk-l2zvka (owner's rule): on Debian the installer installs the
            # driver itself (licence recorded, Secure Boot refused, reboot only
            # when allowed). Other distros keep the printed advice.
            if [[ "$os_name" == "Linux" ]] && _os_release_is_debian && command -v apt-get >/dev/null 2>&1; then
                install_nvidia_driver_debian || true
            else
                _advise_nvidia_driver_unloaded
            fi
        fi
    fi

    # ── AMD ROCm / AMDGPU ───────────────────────────────────────────
    local amd_on_bus=0 amd_drm=0 amd_rocm=0
    if command -v lspci >/dev/null 2>&1; then
        if lspci 2>/dev/null | grep -qi "AMD/ATI" | head -1 >/dev/null \
           || lspci 2>/dev/null | grep -E "VGA|3D" | grep -qi "Advanced Micro Devices"; then
            amd_on_bus=1
        fi
    fi
    [[ -e /dev/kfd ]] && amd_drm=1
    [[ -d /opt/rocm ]] && amd_rocm=1

    if (( amd_on_bus || amd_drm )); then
        found_any=1
        if (( amd_rocm && amd_drm )); then
            log "amdgpu: kfd device + ROCm runtime present (HIP / Vulkan available)"
        elif (( amd_drm && ! amd_rocm )); then
            warn "AMD GPU detected with kfd device but ROCm is not installed"
            warn "  the worker will fall back to CPU until ROCm is set up"
            if command -v apt-get >/dev/null 2>&1; then
                warn "  Debian / Ubuntu: see https://rocm.docs.amd.com/projects/install-on-linux/en/latest/"
            elif command -v dnf >/dev/null 2>&1; then
                warn "  Fedora: sudo dnf install rocm-hip rocm-opencl"
            elif command -v pacman >/dev/null 2>&1; then
                warn "  Arch: sudo pacman -S rocm-hip-runtime rocm-opencl-runtime"
            fi
        elif (( amd_on_bus && ! amd_drm )); then
            warn "AMD GPU on the PCIe bus but the amdgpu kernel module is not loaded"
            warn "  ensure the amdgpu driver is enabled in your kernel and reboot"
        fi
    fi

    # ── Intel Arc / iGPU (Vulkan via Mesa) ──────────────────────────
    local intel_gpu=0
    if command -v lspci >/dev/null 2>&1; then
        if lspci 2>/dev/null | grep -E "VGA|3D" | grep -qi "Intel Corporation"; then
            intel_gpu=1
        fi
    fi
    if (( intel_gpu )); then
        found_any=1
        if [[ -d /sys/class/drm/card0 ]] || [[ -d /sys/class/drm/card1 ]]; then
            log "intel gpu: present (Vulkan via Mesa, no separate driver install needed on most distros)"
        else
            warn "Intel GPU detected on the PCIe bus but no DRM device — install mesa-vulkan-drivers"
        fi
    fi

    # ── Rockchip RKNPU ──────────────────────────────────────────────
    local rknpu_present=0
    if [[ -e /dev/rknpu ]]; then
        rknpu_present=1
    else
        for _npu_devfreq in /sys/class/devfreq/*.npu; do
            [[ -d "$_npu_devfreq" ]] && { rknpu_present=1; break; }
        done
    fi
    if (( rknpu_present )); then
        found_any=1
        # rkllama might be installed as a top-level command, or as a
        # venv-local entrypoint under ~/rkllama/rkllama-env/bin. Check
        # both — the install-rknpu.sh layout uses the venv path.
        local rkllama_found=0
        if command -v rkllama >/dev/null 2>&1; then
            rkllama_found=1
        elif [[ -x "$HOME/rkllama/rkllama-env/bin/rkllama_server" ]]; then
            rkllama_found=1
        fi
        if (( rkllama_found )); then
            log "rknpu: device present + rkllama backend installed"
        else
            warn "Rockchip NPU detected but rkllama is not installed"
            warn "  worker will run without NPU acceleration until you install rkllama"
            warn "  run: sudo bash scripts/install-rknpu.sh    (or set TAOS_RKNPU_SETUP=1 before re-running this installer to opt in automatically)"
            warn "  see: https://github.com/notpunchnox/rkllama"
            # Chained auto-install: if the caller opted in via env var,
            # run scripts/install-rknpu.sh now so rkllama is already
            # serving on :8080 before the worker systemd unit lands.
            if [[ "${TAOS_RKNPU_SETUP:-}" == "1" || "${TAOS_RKNPU_SETUP:-}" == "true" ]]; then
                local rknpu_script=""
                if [[ -x "$(dirname "$0")/install-rknpu.sh" ]]; then
                    rknpu_script="$(dirname "$0")/install-rknpu.sh"
                elif [[ -x "$INSTALL_DIR/scripts/install-rknpu.sh" ]]; then
                    rknpu_script="$INSTALL_DIR/scripts/install-rknpu.sh"
                fi
                if [[ -n "$rknpu_script" ]]; then
                    log "TAOS_RKNPU_SETUP=1 — chaining into $rknpu_script"
                    TAOS_RKNPU_SETUP=1 sudo -E bash "$rknpu_script" --yes \
                        || warn "install-rknpu.sh failed — continuing worker install anyway"
                else
                    warn "TAOS_RKNPU_SETUP=1 but install-rknpu.sh not found locally yet"
                    warn "  it will be available after the worker repo is cloned; run it then"
                fi
            fi
        fi
    fi

    # ── Hailo-10H ───────────────────────────────────────────────
    # The 10H is the only Hailo part with an LLM runtime. It appears as
    # /dev/hailo0 on the AI HAT+2 (PCIe M.2). lspci -d 1e60: reports
    # "10h"/"hailo-10" for a 10H; any other /dev/hailo* node is an 8/8L
    # vision-class device and must NOT trigger the LLM installer.
    # TAOS_FORCE_HAILO=1 forces the branch on bench boxes without a node.
    local hailo_present=0
    if [[ "${TAOS_FORCE_HAILO:-}" == "1" || "${TAOS_FORCE_HAILO:-}" == "true" ]]; then
        hailo_present=1
    elif [[ -e /dev/hailo0 ]]; then
        if command -v lspci >/dev/null 2>&1 && lspci -d 1e60: 2>/dev/null | grep -Eiq '10h|hailo-10'; then
            hailo_present=1
        elif command -v hailortcli >/dev/null 2>&1 && hailortcli fw-control identify 2>/dev/null | grep -Eiq '10h|hailo-10'; then
            hailo_present=1
        fi
    fi
    if (( hailo_present )); then
        found_any=1
        # hailo-ollama may already be installed and serving on 7836.
        local hailo_ollama_found=0
        if command -v hailo-ollama >/dev/null 2>&1; then
            hailo_ollama_found=1
        elif systemctl is-enabled hailo-ollama.service >/dev/null 2>&1; then
            hailo_ollama_found=1
        fi
        if (( hailo_ollama_found )); then
            log "hailo: device present + hailo-ollama backend installed"
        else
            warn "Hailo-10H detected but hailo-ollama is not installed"
            warn "  worker will run without NPU acceleration until you install hailo-ollama"
            warn "  run: sudo bash scripts/install-hailo.sh    (or set TAOS_HAILO_SETUP=1 before re-running this installer to opt in automatically)"
            warn "  upstream: https://github.com/hailo-ai/hailo-ollama"
            # Chained auto-install: if the caller opted in via env var,
            # run scripts/install-hailo.sh now so hailo-ollama is already
            # serving on :7836 before the worker systemd unit lands.
            if [[ "${TAOS_HAILO_SETUP:-}" == "1" || "${TAOS_HAILO_SETUP:-}" == "true" ]]; then
                local hailo_script=""
                if [[ -x "$(dirname "$0")/install-hailo.sh" ]]; then
                    hailo_script="$(dirname "$0")/install-hailo.sh"
                elif [[ -x "$INSTALL_DIR/scripts/install-hailo.sh" ]]; then
                    hailo_script="$INSTALL_DIR/scripts/install-hailo.sh"
                fi
                if [[ -n "$hailo_script" ]]; then
                    log "TAOS_HAILO_SETUP=1 - chaining into $hailo_script"
                    chain_hailo_installer "$hailo_script"
                else
                    warn "TAOS_HAILO_SETUP=1 but install-hailo.sh not found locally yet"
                    warn "  it will be available after the worker repo is cloned; run it then"
                fi
            fi
        fi
    fi

    # ── Apple Silicon (handled in macOS path) ───────────────────────
    if (( ! found_any )); then
        log "no discrete accelerator detected — worker will run on CPU"
    fi
}

detect_and_advise_accelerators

# Detect macOS — incus is Linux-only (used by the incus enrollment check below)
if [[ "$os_name" == "Darwin" ]]; then
    log "macOS detected — incus is Linux-only; skipping LXC enrollment"
    log "  set TAOS_SKIP_INCUS=1 to suppress this message on future runs"
    TAOS_SKIP_INCUS=1
fi

# --- bundled Ollama backend (TAOS-namespaced) ----------------------------
#
# install-worker.sh installs a TAOS-namespaced Ollama by default so a
# fresh worker comes up with at least one functional inference backend
# out of the box. Without this, the worker registers with the controller
# but reports zero backends until the user manually installs something.
#
# Crucially, this is *not* a system-wide Ollama install:
#
#   - Binary lives at $INSTALL_DIR/backends/ollama/bin/ollama
#       NOT /usr/local/bin/ollama
#   - Models live at $INSTALL_DIR/backends/ollama/models/
#       NOT ~/.ollama/models
#   - Listens on TAOS_OLLAMA_PORT (default 21434)
#       NOT 11434
#   - Runs as a dedicated systemd unit named taos-ollama.service
#       NOT ollama.service
#   - Removing the worker removes only the namespaced files
#
# This means a user with an existing ollama install (their own models,
# their own port, their own service) keeps everything they had — TAOS
# adds its own ollama alongside on a different port. The worker
# auto-detects both and the controller routes between them.
#
# Skip with TAOS_NO_OLLAMA=1 if you have an existing ollama you want
# to be the only one, or you don't need any LLM backend at all (e.g.
# this worker only does image gen via the NPU).

install_taos_ollama() {
    if [[ "$WORKER_MODE" == "in-place" ]]; then
        log "in-place mode: skipping bundled Ollama install"
        return 0
    fi
    if [[ "${TAOS_NO_OLLAMA:-}" == "1" || "${TAOS_NO_OLLAMA:-}" == "true" ]]; then
        log "TAOS_NO_OLLAMA=1 — skipping bundled Ollama install"
        return 0
    fi

    local ollama_dir="$INSTALL_DIR/backends/ollama"
    local ollama_bin="$ollama_dir/bin/ollama"
    local ollama_models="$ollama_dir/models"
    local ollama_port="${TAOS_OLLAMA_PORT:-21434}"

    if [[ -x "$ollama_bin" ]]; then
        log "TAOS-namespaced Ollama already installed at $ollama_bin — skipping download"
    else
        log "installing TAOS-namespaced Ollama into $ollama_dir (will not touch any existing system Ollama)"
        mkdir -p "$ollama_dir/bin" "$ollama_models"

        # Pull the static linux binary directly. Avoids the upstream
        # install.sh which auto-installs cuda-drivers system-wide and
        # creates /usr/local/bin/ollama + /etc/systemd/system/ollama.service —
        # both things we never want.
        #
        # Pinned to a specific Ollama release rather than /releases/latest to
        # avoid pulling an untested version on fresh installs.
        # Update TAOS_OLLAMA_VERSION when a new Ollama release is validated.
        # Pinned: 2026-06-07
        local ollama_version="${TAOS_OLLAMA_VERSION:-0.9.0}"
        local arch_suffix
        case "$arch" in
            x86_64)  arch_suffix="amd64" ;;
            aarch64|arm64) arch_suffix="arm64" ;;
            *) warn "unsupported arch '$arch' for bundled Ollama — skipping"; return 0 ;;
        esac

        local ollama_url="https://github.com/ollama/ollama/releases/download/v${ollama_version}/ollama-linux-${arch_suffix}.tar.zst"
        local tmp_dir="$ollama_dir/.download"
        mkdir -p "$tmp_dir"

        # zstd may not be installed by default on minimal images
        if ! command -v zstd >/dev/null 2>&1; then
            if command -v apt-get >/dev/null 2>&1; then
                sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq zstd
            elif command -v dnf >/dev/null 2>&1; then
                sudo dnf install -y -q zstd
            elif command -v pacman >/dev/null 2>&1; then
                sudo pacman -S --noconfirm --needed zstd
            elif command -v apk >/dev/null 2>&1; then
                sudo apk add --no-cache zstd
            fi
        fi

        if ! curl -fsSL --retry 3 -o "$tmp_dir/ollama.tar.zst" "$ollama_url"; then
            warn "failed to download bundled Ollama from $ollama_url"
            warn "  worker will start with no LLM backend; install one manually"
            return 0
        fi

        # Verify SHA256 of the downloaded tarball against the pinned checksum.
        # Ollama publishes per-release SHA256 sums at:
        #   https://github.com/ollama/ollama/releases/download/v<ver>/sha256sums.txt
        # TAOS_OLLAMA_SHA256_AMD64 / TAOS_OLLAMA_SHA256_ARM64 can be set in the
        # environment to supply the expected digest. If not set, verification is
        # skipped with a warning — set these in production to close this gap.
        # Pinned: 2026-06-07 for v0.9.0
        local ollama_sha256_var="TAOS_OLLAMA_SHA256_${arch_suffix^^}"
        local ollama_expected_sha256="${!ollama_sha256_var:-}"
        if [[ -n "$ollama_expected_sha256" ]]; then
            local ollama_actual_sha256
            ollama_actual_sha256="$(sha256sum "$tmp_dir/ollama.tar.zst" | awk '{print $1}')"
            if [[ "$ollama_actual_sha256" != "$ollama_expected_sha256" ]]; then
                warn "SHA256 mismatch for ollama-linux-${arch_suffix}.tar.zst"
                warn "  expected: $ollama_expected_sha256"
                warn "  got:      $ollama_actual_sha256"
                warn "  worker will start with no LLM backend"
                rm -rf "$tmp_dir"
                return 0
            fi
            log "Ollama tarball sha256 ok (${ollama_actual_sha256:0:16}…)"
        else
            warn "TAOS_OLLAMA_SHA256_${arch_suffix^^} not set — skipping tarball SHA256 check"
            warn "  Set this env var to the sha256 from https://github.com/ollama/ollama/releases/download/v${ollama_version}/sha256sums.txt"
        fi

        # Extract — Ollama tar.zst contains bin/ + lib/ at the root
        if ! (cd "$tmp_dir" && tar --use-compress-program=unzstd -xf ollama.tar.zst); then
            warn "failed to extract Ollama tarball"
            return 0
        fi

        # Move the binary + libs into the namespaced dir
        if [[ -f "$tmp_dir/bin/ollama" ]]; then
            mv "$tmp_dir/bin/ollama" "$ollama_bin"
            chmod +x "$ollama_bin"
        else
            warn "Ollama tarball did not contain bin/ollama at the expected path"
            return 0
        fi
        if [[ -d "$tmp_dir/lib" ]]; then
            mkdir -p "$ollama_dir/lib"
            cp -r "$tmp_dir/lib/." "$ollama_dir/lib/"
        fi
        rm -rf "$tmp_dir"

        log "TAOS Ollama installed at $ollama_bin"
    fi

    # systemd unit — system-level if we have sudo, user-level otherwise.
    # Names the unit 'taos-ollama' explicitly so it doesn't collide
    # with the user's own ollama.service if they have one.
    local unit_path="/etc/systemd/system/taos-ollama.service"
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"

    if have_root_or_sudo; then
        $sudo_cmd tee "$unit_path" > /dev/null <<EOF
[Unit]
Description=TinyAgentOS bundled Ollama (TAOS-namespaced)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
Group=$(id -gn)
Environment=OLLAMA_HOST=127.0.0.1:$ollama_port
Environment=OLLAMA_MODELS=$ollama_models
Environment=LD_LIBRARY_PATH=$ollama_dir/lib:$ollama_dir/lib/ollama
ExecStart=$ollama_bin serve
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
        $sudo_cmd systemctl daemon-reload
        $sudo_cmd systemctl enable --now taos-ollama.service
        log "taos-ollama.service running on 127.0.0.1:$ollama_port"
        log "  models dir: $ollama_models"
        log "  to add a model:  OLLAMA_HOST=127.0.0.1:$ollama_port $ollama_bin pull qwen3:4b"
    else
        warn "no sudo available — skipping systemd unit install for taos-ollama"
        warn "  start manually: OLLAMA_HOST=127.0.0.1:$ollama_port OLLAMA_MODELS=$ollama_models $ollama_bin serve &"
    fi
}

# --- in-place worker (TAOS_WORKER_MODE=in-place) ---------------------------

# The taos system user: no password, no login shell, no group grants. It owns
# the install and state dirs; its only root action is the one deploy helper.
ensure_taos_user() {
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    if getent passwd taos >/dev/null 2>&1; then
        log "user taos already exists"
    else
        $sudo_cmd useradd --system --home-dir /var/lib/taos-cluster-worker \
            --shell /usr/sbin/nologin taos
        log "created system user taos (no password, no login shell)"
    fi
    $sudo_cmd mkdir -p "$WORKER_STATE_DIR"
    # Round 2 item 2: chown ONLY the state dir itself, never its dirname (a
    # /opt/<x>/<y> state dir would chown /opt/<x>, and a dirname of /opt would
    # chown /opt). The worker root itself stays root-owned too (see
    # check_state_dir_on_disk).
    # Re-checked here (the parent is root-owned by now, so taos cannot swap
    # the entry between this test and the chown/chmod below).
    [[ -L "$WORKER_STATE_DIR" ]] && die "state dir $WORKER_STATE_DIR is a symlink; refusing"
    $sudo_cmd chown -R taos "$WORKER_STATE_DIR"
    # The state dir holds the worker signing key: private to taos (root made
    # it with the default umask, 0755). Its parent stays root-owned.
    $sudo_cmd chmod 700 "$WORKER_STATE_DIR"
    $sudo_cmd chown -R taos "$INSTALL_DIR"
}

validate_incus_port() {
    local port="${TAOS_INCUS_PORT:-}"
    [[ -z "$port" ]] && return 0
    # Plain decimal only: bash arithmetic reads a leading 0 as octal, so 077777
    # would pass here as 32767 while the worker parses it as 77777.
    if ! [[ "$port" =~ ^[1-9][0-9]{4}$ ]] || (( 10#$port < 30000 || 10#$port > 32767 )); then
        die "TAOS_INCUS_PORT=$port is outside the taOS safe port range 30000-32767"
    fi
}

# Append the port to the machine registry unless it is already listed.
record_incus_port() {
    local port="${TAOS_INCUS_PORT:-}"
    [[ -z "$port" ]] && return 0
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    if [[ -f "$PORTS_TSV" ]] && awk -F'\t' -v p="$port" '$1 == p {f=1} END {exit !f}' "$PORTS_TSV"; then
        log "port $port already listed in $PORTS_TSV"
        return 0
    fi
    $sudo_cmd mkdir -p "$(dirname "$PORTS_TSV")"
    printf '%s\ttaos-incus\tworker incus listener\n' "$port" | $sudo_cmd tee -a "$PORTS_TSV" > /dev/null
    log "recorded port $port in $PORTS_TSV"
}

# TAOS_INCUS_ENROLL=1: the one root step that lets the controller use this
# host's incus, inside one restricted project. `taos` gets no incus rights.
enrol_incus_in_place() {
    [[ "${TAOS_INCUS_ENROLL:-}" == "1" ]] || return 0
    if ! command -v incus >/dev/null 2>&1; then
        log "incus is not installed: this worker is not enrolled"
        return 0
    fi
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    local src="$INSTALL_DIR/tinyagentos/worker/incus_enroll_root.py" dir copy got rc=0
    [[ -f "$src" && ! -L "$src" ]] || die "cannot enrol: $src is missing from this checkout (branch $BRANCH)"
    dir="$($sudo_cmd mktemp -d)" || die "cannot enrol: no temporary directory"
    copy="$dir/incus_enroll_root.py"
    $sudo_cmd cp "$src" "$copy"
    got="$($sudo_cmd sha256sum "$copy" | cut -d' ' -f1)"
    if [[ "$got" != "$INCUS_ENROLL_SHA256" ]]; then
        $sudo_cmd rm -f "$copy"
        $sudo_cmd rmdir "$dir"
        die "cannot enrol: $src does not match this installer; use the installer from the same branch ($BRANCH)"
    fi
    local args=("$CONTROLLER_URL" --name "$WORKER_NAME" --state-dir "$WORKER_STATE_DIR"
        --project "${TAOS_INCUS_PROJECT:-taos}" --port "${TAOS_INCUS_PORT:-30900}"
        --ports-file "$PORTS_TSV")
    [[ "${TAOS_INCUS_REPLACE_LISTENER:-}" == "1" ]] && args+=(--replace-listener)
    $sudo_cmd "$ENROL_PYTHON" -I "$copy" "${args[@]}" || rc=$?
    $sudo_cmd rm -f "$copy"
    $sudo_cmd rmdir "$dir"
    (( rc == 0 )) || die "the worker is installed and running, but incus enrolment was refused (reason above); fix it and re-run with TAOS_INCUS_ENROLL=1"
}

# Foreground pairing as taos so the PIN prints on this terminal.
pair_in_place() {
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    [[ -n "$CONTROLLER_URL" ]] || die "in-place mode needs the controller URL: install-worker.sh http://<controller-ip>:6969"
    log "pairing with $CONTROLLER_URL as taos (enter the PIN in taOS > Cluster > Add worker)"
    # PYTHONUNBUFFERED so the PIN is not lost in Python's stdio buffer when
    # this run has no tty (output to a file / pipe / ssh without a tty); the
    # pairing step otherwise blocks waiting for the admin to type the PIN.
    # Round 2 item 7: run_manual_pairing raises TimeoutError after 600 s with a
    # message that names the wrong user and state dir. Catch the failed
    # foreground pairing here, tell the user to re-run the installer (which
    # re-derives the right user + state dir and mints a fresh PIN), and exit
    # non-zero so nothing is left half-started.
    if ! $sudo_cmd runuser -u taos -- env TAOS_WORKER_STATE_DIR="$WORKER_STATE_DIR" PYTHONUNBUFFERED=1 \
        "$INSTALL_DIR/.venv/bin/python" -m tinyagentos.worker "$CONTROLLER_URL" \
        --name "$WORKER_NAME" --pair-only; then
        die "pairing with $CONTROLLER_URL did not complete; re-run install-worker.sh with the same settings to get a new PIN"
    fi
}

# --- clone / update the repo ---------------------------------------------
# Must happen BEFORE install_taos_ollama so git clone gets an empty
# directory to work with. install_taos_ollama then drops its bundled
# Ollama into $INSTALL_DIR/backends/ollama inside the cloned repo.

clone_or_update_repo

install_taos_ollama

# --- python venv + worker-only deps --------------------------------------

setup_python_venv

# --- first-boot benchmark -----------------------------------------------

# The benchmark runner does NOT register the worker: it POSTs an unsigned
# report to /api/workers/{id}/benchmark/results using the worker name /
# hostname as the id (tinyagentos/benchmark/runner.py). In-place pairing
# registers the worker properly, so the first-boot benchmark is skipped there
# and runs later from the Cluster app instead.
if [[ "$WORKER_MODE" == "in-place" ]]; then
    log "benchmark runs after pairing from the Cluster app"
elif [[ -z "${TAOS_SKIP_BENCHMARK:-}" ]]; then
    log "running initial worker benchmark (first-join only — subsequent runs are manual)"
    ./.venv/bin/python -m tinyagentos.benchmark.runner \
        --report-to "$CONTROLLER_URL" \
        --worker-name "$WORKER_NAME" \
        --first-join \
    || warn "benchmark runner not available yet — skipping (worker will run without baseline scores)"
fi

if [[ "$WORKER_MODE" == "in-place" ]]; then
    # The state-dir / install-dir guards ran at the top of the script, before
    # anything touched disk (round 2 item 1); here we only create the taos user
    # and hand it the dirs.
    ensure_taos_user
fi

# --- incus enrollment (after worker registration) ------------------------
# The controller's /incus-enroll endpoint returns 404 for unknown workers, so
# enrollment must come after the worker is registered. In lxc mode the pairing
# step (pair_worker, inside install_and_enroll_incus) registers it; in in-place
# mode pairing registers it and enrollment is skipped entirely below.

if [[ "$WORKER_MODE" == "in-place" ]]; then
    log "in-place mode: incus install and enrollment skipped"
elif [[ "${TAOS_SKIP_INCUS:-}" == "1" || "${TAOS_SKIP_INCUS:-}" == "true" ]]; then
    log "TAOS_SKIP_INCUS=1 — skipping incus install and enrollment"
else
    if [[ "$os_name" == "Linux" ]]; then
        install_and_enroll_incus
    fi
fi

# --- system service install ---------------------------------------------

# A system-level unit is preferred whenever the script has sudo access
# (which is always true on Linux because the apt/dnf/etc step earlier
# already used sudo). System units survive logout, run from boot, and
# avoid the PAM-session gymnastics required for `systemctl --user` on a
# fresh host where the install user has never had an active login.
#
# The user-mode path is kept as a fallback for the rare environment
# where sudo is genuinely unavailable.

# have_root_or_sudo is defined at the top of the script so early stages
# (ollama systemd install) can use it too. The stanza below is retained
# as a no-op so the original code structure stays intact.
_unused_have_root_or_sudo() {
    if [[ "$(id -u)" = "0" ]]; then
        return 0
    fi
    if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
        return 0
    fi
    return 1
}

install_deploy_helper() {
    local sudo_cmd=""
    if [[ "$(id -u)" != "0" ]]; then sudo_cmd="sudo"; fi

    local helper_src="$INSTALL_DIR/scripts/taos-deploy-helper.sh"
    local helper_dst="$HELPER_DST"

    if [[ -f "$helper_src" ]]; then
        $sudo_cmd cp "$helper_src" "$helper_dst"
        $sudo_cmd chmod 755 "$helper_dst"
        log "installed $helper_dst"
    else
        warn "deploy helper not found at $helper_src — remote backend deployment will not work"
        return
    fi

    # Sudoers drop-in: let the worker user run the deploy helper without a
    # password. Only this one script is allowed — the worker cannot execute
    # arbitrary commands as root.
    local sudoers="$SUDOERS_FILE"
    $sudo_cmd tee "$sudoers" > /dev/null <<SUDOERS
# TinyAgentOS worker — passwordless backend deployment
# Allows the controller to install/update backends on this worker
# without SSH or interactive password prompts.
$WORKER_USER ALL=(ALL) NOPASSWD: $helper_dst
SUDOERS
    $sudo_cmd chmod 440 "$sudoers"
    log "sudoers drop-in installed at $sudoers - $WORKER_USER can run $helper_dst without password"
}

install_linux_systemd_in_place() {
    local sudo_cmd=""
    [[ "$(id -u)" != "0" ]] && sudo_cmd="sudo"
    validate_incus_port

    # The service never enrols: `taos` has no incus rights. See
    # enrol_incus_in_place for the root step.
    local flags="--headless --join-in-place --no-incus-enroll"
    if [[ -n "${TAOS_INCUS_PORT:-}" ]]; then
        flags="$flags --incus-port $TAOS_INCUS_PORT"
    fi

    # No deploy helper / sudoers drop-in in in-place mode (Jay ruling, fix
    # round): the narrow helper allow-list (tsk-yqnv6q) is not built yet, so
    # remote engine installs do not arrive. Do NOT write /etc/sudoers.d here.
    log "remote engine installs arrive with the helper allow-list (not installed in-place yet)"

    $sudo_cmd tee "$WORKER_UNIT_PATH" > /dev/null <<UNIT
[Unit]
Description=TinyAgentOS Worker (join-in-place)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=taos
UMask=0077
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/.venv/bin/python -m tinyagentos.worker $CONTROLLER_URL --name $WORKER_NAME $flags
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=TAOS_WORKER_STATE_DIR=$WORKER_STATE_DIR

[Install]
WantedBy=multi-user.target
UNIT
    log "installed $WORKER_UNIT_PATH (runs as taos)"
    record_incus_port
    $sudo_cmd systemctl daemon-reload
    $sudo_cmd systemctl enable --now tinyagentos-worker
    # Re-run (fix round item 6, round 2): restart ONLY when in_place_host_setup
    # actually stopped the unit (IN_PLACE_UNIT_STOPPED). A fresh install has no
    # prior stop, and `is-enabled` is true straight after `enable --now`, so the
    # old is-enabled check restarted fresh installs too. No `|| true`: if the
    # unit is not active after the restart, fail loudly.
    if [[ "${IN_PLACE_UNIT_STOPPED:-0}" == "1" ]]; then
        $sudo_cmd systemctl restart tinyagentos-worker
    fi
    if ! $sudo_cmd systemctl is-active --quiet tinyagentos-worker 2>/dev/null; then
        die "tinyagentos-worker is not active after install; check: journalctl -u tinyagentos-worker -n 50"
    fi
    log "worker running as system service (join-in-place)"
    IN_PLACE_DONE=1
    log "logs:  journalctl -u tinyagentos-worker -f"
}

install_linux_systemd_system() {
    local unit="$WORKER_UNIT_PATH"
    local sudo_cmd=""
    if [[ "$(id -u)" != "0" ]]; then
        sudo_cmd="sudo"
    fi

    # Deploy helper for remote backend management from the controller UI
    install_deploy_helper

    $sudo_cmd tee "$unit" > /dev/null <<EOF
[Unit]
Description=TinyAgentOS Worker
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
Group=$(id -gn)
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/.venv/bin/python -m tinyagentos.worker $CONTROLLER_URL --name $WORKER_NAME
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=TAOS_WORKER_STATE_DIR=$INSTALL_DIR/.taos-worker-state

[Install]
WantedBy=multi-user.target
EOF
    log "installed $unit (system unit, runs as $USER)"
    $sudo_cmd systemctl daemon-reload
    # restart, not "enable --now": on a re-run the unit is already active and
    # --now would leave the old process serving the old code.
    $sudo_cmd systemctl enable tinyagentos-worker
    $sudo_cmd systemctl restart tinyagentos-worker
    log "worker running as system service"
    log "check: systemctl status tinyagentos-worker"
    log "logs:  journalctl -u tinyagentos-worker -f"
}

install_linux_systemd_user() {
    local unit_dir="$HOME/.config/systemd/user"
    local unit="$unit_dir/tinyagentos-worker.service"
    mkdir -p "$unit_dir"
    cat > "$unit" <<EOF
[Unit]
Description=TinyAgentOS Worker
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/.venv/bin/python -m tinyagentos.worker $CONTROLLER_URL --name $WORKER_NAME
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=TAOS_WORKER_STATE_DIR=$INSTALL_DIR/.taos-worker-state

[Install]
WantedBy=default.target
EOF
    log "installed $unit (user unit fallback — sudo unavailable)"

    # Make the user manager start on boot without an active login. Must
    # happen BEFORE the systemctl --user calls so the user bus is up.
    loginctl enable-linger "$USER" 2>/dev/null || true

    # When run from a non-interactive context (curl|bash, ssh -c, etc),
    # XDG_RUNTIME_DIR may be unset and systemctl --user can't find the
    # user bus. Set it explicitly and wait briefly for the user manager
    # to come up after enable-linger.
    export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
    local tries=0
    while [[ $tries -lt 10 ]] && ! systemctl --user is-system-running >/dev/null 2>&1; do
        sleep 1
        tries=$((tries + 1))
    done

    if ! systemctl --user daemon-reload 2>/dev/null; then
        warn "user systemd not reachable — leaving the unit on disk so it activates on next login"
        warn "to start manually: systemctl --user daemon-reload && systemctl --user enable --now tinyagentos-worker"
        return 0
    fi
    # restart, not "enable --now": on a re-run the unit is already active and
    # --now would leave the old process serving the old code.
    systemctl --user enable tinyagentos-worker
    systemctl --user restart tinyagentos-worker
    log "worker running as user systemd service"
    log "check: systemctl --user status tinyagentos-worker"
    log "logs:  journalctl --user -u tinyagentos-worker -f"
}

install_linux_systemd() {
    if [[ "$WORKER_MODE" == "in-place" ]]; then
        install_linux_systemd_in_place
    elif have_root_or_sudo; then
        install_linux_systemd_system
    else
        install_linux_systemd_user
    fi
}

install_macos_launchd() {
    local plist_dir="$HOME/Library/LaunchAgents"
    local plist="$plist_dir/com.tinyagentos.worker.plist"
    # detect_macos_accelerator ran in the Darwin deps branch above; fall back
    # to the CPU class if the script is sourced or re-run partially.
    local resources="${TAOS_WORKER_RESOURCES:-cpu-inference}"
    mkdir -p "$plist_dir"
    cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>com.tinyagentos.worker</string>
    <key>ProgramArguments</key>
    <array>
        <string>$INSTALL_DIR/.venv/bin/python</string>
        <string>-m</string>
        <string>tinyagentos.worker</string>
        <string>$CONTROLLER_URL</string>
        <string>--name</string>
        <string>$WORKER_NAME</string>
    </array>
    <key>WorkingDirectory</key><string>$INSTALL_DIR</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key><string>1</string>
        <key>TAOS_WORKER_STATE_DIR</key><string>$INSTALL_DIR/.taos-worker-state</string>
        <key>TAOS_WORKER_RESOURCES</key><string>$resources</string>
    </dict>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key><string>$INSTALL_DIR/worker.log</string>
    <key>StandardErrorPath</key><string>$INSTALL_DIR/worker.err</string>
</dict>
</plist>
EOF
    log "installed $plist"
    log "resource classes: $resources"
    launchctl unload "$plist" 2>/dev/null || true
    launchctl load "$plist"
    log "worker running as launchd agent"
    log "check: launchctl list | grep tinyagentos"
    log "logs:  tail -f $INSTALL_DIR/worker.log"
}

# --- pairing (macOS) ------------------------------------------------------
#
# On Linux the pair step runs inside install_and_enroll_incus, which the
# Darwin branch skips outright (incus is Linux-only). A Mac still has to crank
# its signing key into the state dir install_macos_launchd bakes into the
# plist, or the launchd worker boots "not paired" and never registers, which
# is the whole point of #37. Running it here puts it after the venv exists and
# before the plist is written.

if [[ "$os_name" == "Darwin" && "$SERVICE_MODE" != "skip" ]]; then
    pair_worker
fi

if [[ "${WORKER_MODE:-lxc}" == "in-place" && "$SERVICE_MODE" != "skip" ]]; then
    pair_in_place
fi

if [[ "$SERVICE_MODE" == "skip" ]]; then
    [[ "${TAOS_INCUS_ENROLL:-}" == "1" ]] && warn "TAOS_INCUS_ENROLL needs the worker service: not enrolling with TAOS_SERVICE=skip"
    log "TAOS_SERVICE=skip — not installing a service unit"
    log "run manually: cd $INSTALL_DIR && ./.venv/bin/python -m tinyagentos.worker $CONTROLLER_URL --name $WORKER_NAME"
else
    case "$os_name" in
        Linux) install_linux_systemd ;;
        Darwin) install_macos_launchd ;;
    esac
    # After the service is up: the controller only enrols a registered worker.
    if [[ "${WORKER_MODE:-lxc}" == "in-place" ]]; then
        enrol_incus_in_place
    fi
fi

log "install complete"
log "worker name: $WORKER_NAME"
log "controller:  $CONTROLLER_URL"
log "install dir: $INSTALL_DIR"
case "$os_name" in
    Darwin)
        relaunch_cmd="launchctl unload $HOME/Library/LaunchAgents/com.tinyagentos.worker.plist && launchctl load $HOME/Library/LaunchAgents/com.tinyagentos.worker.plist"
        log "resource classes: ${TAOS_WORKER_RESOURCES:-cpu-inference}"
        log "to upgrade later: cd $INSTALL_DIR && git pull && $relaunch_cmd"
        ;;
    *)
        if have_root_or_sudo; then
            log "to upgrade later: cd $INSTALL_DIR && git pull && sudo systemctl restart tinyagentos-worker"
        else
            log "to upgrade later: cd $INSTALL_DIR && git pull && systemctl --user restart tinyagentos-worker"
        fi
        ;;
esac

# tsk-l2zvka: the service unit is in place now, so a pending NVIDIA-driver
# reboot (TAOS_ALLOW_REBOOT=1 or an interactive yes) is safe to run last. The
# worker service is enabled and restarts at boot, so its heartbeat re-probes
# the GPU; no resume unit is needed.
reboot_for_nvidia_if_pending

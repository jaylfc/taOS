#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Real end-to-end proof for taos-desktop-session + taos-network inside a throwaway Debian 13 container
# with REAL ifupdown, dhcpcd/dhclient, and NetworkManager.
#
# Refuses to run outside a container so it can never touch a real machine's network.
# Usage (inside a throwaway Debian 13 Incus/Docker/Podman container as root):
#   sh distro/tests/network_real.sh /path/to/taos-desktop-session_*.deb [IFACE]
set -eu

# ---- Container guard (refuse bare metal / VMs) ----
is_container=0
if command -v systemd-detect-virt >/dev/null 2>&1; then
    if systemd-detect-virt --container --quiet; then
        is_container=1
    fi
fi
if [ "$is_container" -eq 0 ] && [ -f /run/.containerenv -o -f /.dockerenv -o -n "${container:-}" ]; then
    is_container=1
fi
if [ "$is_container" -eq 0 ]; then
    echo "network_real.sh: REFUSING to run outside a throwaway container." >&2
    exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
    echo "network_real.sh: run as root inside the throwaway container." >&2
    exit 1
fi

DEB=${1:?usage: network_real.sh /path/to/taos-desktop-session_*.deb [IFACE]}
IFACE=${2:-eth0}
[ -f "$DEB" ] || { echo "network_real.sh: deb not found: $DEB" >&2; exit 1; }

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "PASS: $*"; }

get_addrs() {
    ip -o -4 addr show dev "$IFACE" scope global | awk '{print $4}' | sort
}

get_mtu() {
    ip -o link show dev "$IFACE" | awk '{for(i=1;i<=NF;i++) if($i=="mtu") {print $(i+1); exit}}'
}

check_no_lock_refusal() {
    if printf '%s\n' "$1" | grep -qi "already in progress"; then
        fail "unexpected lock refusal: $1"
    fi
}

dhcp_client_running() {
    ps -eo comm=,args= | awk -v iface="$IFACE" '
        ($1 == "dhcpcd" || $1 == "dhclient") && index($0, iface) > 0 { found=1 }
        END { exit !found }
    '
}

assert_ifupdown_restored() {
    label=$1
    # dhcpcd/dhclient needs 5-10s to acquire lease and run post-up hooks
    waited=0
    while [ "$waited" -lt 20 ]; do
        cur_addrs=$(get_addrs)
        if [ "$cur_addrs" = "$addrs_before" ]; then
            break
        fi
        sleep 1
        waited=$((waited + 1))
    done
    cur_addrs=$(get_addrs)
    [ "$cur_addrs" = "$addrs_before" ] || fail "$label: addresses did not match baseline (want: [$addrs_before], got: [$cur_addrs])"
    cur_mtu=$(get_mtu)
    [ "$cur_mtu" = "$mtu_before" ] || fail "$label: mtu did not match baseline (want: $mtu_before, got: $cur_mtu)"
    # Lock must be free (no DHCP client holding fd 9)
    if command -v flock >/dev/null 2>&1; then
        flock -n /var/lib/taos/network/lock true || fail "$label: /var/lib/taos/network/lock is still held!"
    fi
    # DHCP client must still be alive (not killed by systemd cgroup teardown)
    if ! dhcp_client_running; then
        fail "$label: no live dhcpcd/dhclient process for $IFACE after restore"
    fi
    pass "$label: all addresses ($cur_addrs), mtu=$cur_mtu, lock free, DHCP client alive"
}

echo "=== 0. Verify stock /usr/lib/systemd/network/*.network files exist ==="
ls /usr/lib/systemd/network/*.network >/dev/null 2>&1 || fail "expected stock /usr/lib/systemd/network/*.network files"
pass "stock systemd network files present"

echo "=== 1. Record baseline ifupdown + DHCP state for $IFACE ==="
addrs_before=$(get_addrs)
mtu_before=$(get_mtu)
route_before=$(ip route show default dev "$IFACE" | head -n 1)
[ -n "$addrs_before" ] || fail "no IPv4 address on $IFACE before install"
[ -n "$route_before" ] || fail "no default route on $IFACE before install"
pass "baseline $IFACE addrs=($addrs_before) mtu=$mtu_before route=($route_before)"

echo "=== 2. Install taos-desktop-session deb (pulls network-manager + wpasupplicant) ==="
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends "$DEB"
addrs_after=$(get_addrs)
route_after=$(ip route show default dev "$IFACE" | head -n 1)
[ "$addrs_after" = "$addrs_before" ] || fail "addresses changed during install: ($addrs_before) -> ($addrs_after)"
[ "$route_after" = "$route_before" ] || fail "default route changed during install: $route_before -> $route_after"
nm_state=$(nmcli -g GENERAL.STATE device show "$IFACE" | head -n 1)
case "$nm_state" in
    10*|*unmanaged*) pass "cable untouched and unmanaged after install ($nm_state)" ;;
    *) fail "expected $IFACE unmanaged after install, got: $nm_state" ;;
esac

echo "=== 3. take-cable --only-link $IFACE ==="
out=$(/usr/sbin/taos-network take-cable "$IFACE" --only-link 2>&1) || fail "take-cable failed: $out"
check_no_lock_refusal "$out"
uuid=$(sed -n 's/^uuid=//p' "/etc/NetworkManager/system-connections/taos-cable-$IFACE.nmconnection")
dev_info=$(nmcli -g GENERAL.STATE,GENERAL.CON-UUID device show "$IFACE")
printf '%s\n' "$dev_info" | grep -q "100" || fail "device not activated after take-cable: $dev_info"
printf '%s\n' "$dev_info" | grep -Fq "$uuid" || fail "device not using our uuid $uuid: $dev_info"
if dhcp_client_running; then
    fail "old DHCP client still running for $IFACE after take-cable"
fi
pass "take-cable active under NM uuid=$uuid and old DHCP client gone"

echo "=== 4. Turn Ethernet off via NM, wait, confirm it stays off ==="
nmcli connection modify "taos-cable-$IFACE" connection.autoconnect no
nmcli device disconnect "$IFACE"
sleep 5
st_off=$(nmcli -g GENERAL.STATE device show "$IFACE" | head -n 1)
case "$st_off" in
    30*|*disconnected*) pass "cable stayed off after disconnect ($st_off)" ;;
    *) fail "cable came back on unexpectedly ($st_off)" ;;
esac

echo "=== 5. undo-cable restores addresses, mtu, free lock, and live DHCP client ==="
out=$(timeout 60 /usr/sbin/taos-network undo-cable "$IFACE" 2>&1) || fail "undo-cable failed or timed out (>60s): $out"
check_no_lock_refusal "$out"
assert_ifupdown_restored "manual undo-cable"

echo "=== 6. Forced failure: stop NM BEFORE take-cable, verify rescue timer brings everything back ==="
systemctl stop NetworkManager
out=$(TAOS_ROLLBACK_SECONDS=8 /usr/sbin/taos-network take-cable "$IFACE" --only-link 2>&1) && fail "take-cable unexpectedly succeeded with NetworkManager stopped"
check_no_lock_refusal "$out"
echo "Waiting for rollback timer (AccuracySec=1s, 8s delay + DHCP lease)..."
sleep 12
assert_ifupdown_restored "rescue timer"
systemctl start NetworkManager

echo "=== 7. Second take-cable + undo-cable after rescue (proves lock is free and repeatable) ==="
out=$(/usr/sbin/taos-network take-cable "$IFACE" --only-link 2>&1) || fail "second take-cable failed: $out"
check_no_lock_refusal "$out"
out=$(timeout 60 /usr/sbin/taos-network undo-cable "$IFACE" 2>&1) || fail "second undo-cable failed or timed out (>60s): $out"
check_no_lock_refusal "$out"
assert_ifupdown_restored "second undo-cable"

echo "ALL REAL CONTAINER CHECKS PASSED"

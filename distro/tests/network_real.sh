#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Real end-to-end proof for taos-desktop-session + taos-network inside a throwaway Debian 13 container
# with REAL ifupdown, dhcpcd, and NetworkManager.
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

echo "=== 0. Verify stock /usr/lib/systemd/network/*.network files exist ==="
ls /usr/lib/systemd/network/*.network >/dev/null 2>&1 || fail "expected stock /usr/lib/systemd/network/*.network files"
pass "stock systemd network files present"

echo "=== 1. Record baseline ifupdown + dhcpcd state for $IFACE ==="
addr_before=$(ip -o -4 addr show dev "$IFACE" scope global | awk '{print $4}' | head -n 1)
route_before=$(ip route show default dev "$IFACE" | head -n 1)
[ -n "$addr_before" ] || fail "no IPv4 address on $IFACE before install"
[ -n "$route_before" ] || fail "no default route on $IFACE before install"
pass "baseline $IFACE addr=$addr_before route=($route_before)"

echo "=== 2. Install taos-desktop-session deb (pulls network-manager + wpasupplicant) ==="
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-remove --no-install-recommends "$DEB"
addr_after=$(ip -o -4 addr show dev "$IFACE" scope global | awk '{print $4}' | head -n 1)
route_after=$(ip route show default dev "$IFACE" | head -n 1)
[ "$addr_after" = "$addr_before" ] || fail "address changed during install: $addr_before -> $addr_after"
[ "$route_after" = "$route_before" ] || fail "default route changed during install: $route_before -> $route_after"
nm_state=$(nmcli -g GENERAL.STATE device show "$IFACE" | head -n 1)
case "$nm_state" in
    10*|*unmanaged*) pass "cable untouched and unmanaged after install ($nm_state)" ;;
    *) fail "expected $IFACE unmanaged after install, got: $nm_state" ;;
esac

echo "=== 3. take-cable --only-link $IFACE ==="
/usr/sbin/taos-network take-cable "$IFACE" --only-link
uuid=$(sed -n 's/^uuid=//p' "/etc/NetworkManager/system-connections/taos-cable-$IFACE.nmconnection")
dev_info=$(nmcli -g GENERAL.STATE,GENERAL.CON-UUID device show "$IFACE")
printf '%s\n' "$dev_info" | grep -q "100" || fail "device not activated after take-cable: $dev_info"
printf '%s\n' "$dev_info" | grep -Fq "$uuid" || fail "device not using our uuid $uuid: $dev_info"
if pgrep -af "dhcpcd.*$IFACE" >/dev/null 2>&1; then
    fail "old dhcpcd client still running for $IFACE after take-cable"
fi
pass "take-cable active under NM uuid=$uuid and old dhcpcd gone"

echo "=== 4. Turn Ethernet off via NM, wait, confirm it stays off ==="
nmcli connection modify "taos-cable-$IFACE" connection.autoconnect no
nmcli device disconnect "$IFACE"
sleep 5
st_off=$(nmcli -g GENERAL.STATE device show "$IFACE" | head -n 1)
case "$st_off" in
    30*|*disconnected*) pass "cable stayed off after disconnect ($st_off)" ;;
    *) fail "cable came back on unexpectedly ($st_off)" ;;
esac

echo "=== 5. undo-cable restores address through ifupdown ==="
/usr/sbin/taos-network undo-cable "$IFACE"
addr_restored=$(ip -o -4 addr show dev "$IFACE" scope global | awk '{print $4}' | head -n 1)
[ -n "$addr_restored" ] || fail "no IPv4 address after undo-cable"
pass "undo-cable restored $IFACE ($addr_restored)"

echo "=== 6. Forced failure: stop NM before take-cable, verify rollback timer brings address back ==="
TAOS_ROLLBACK_SECONDS=10 /usr/sbin/taos-network take-cable "$IFACE" --only-link &
pid=$!
sleep 1
systemctl stop NetworkManager
wait "$pid" && fail "take-cable unexpectedly succeeded with NetworkManager stopped"
echo "Waiting 15s for rollback timer to fire..."
sleep 15
addr_rb=$(ip -o -4 addr show dev "$IFACE" scope global | awk '{print $4}' | head -n 1)
[ -n "$addr_rb" ] || fail "rollback timer did not restore IPv4 address on $IFACE"
pass "forced-failure rollback timer restored $IFACE ($addr_rb)"

echo "ALL REAL CONTAINER CHECKS PASSED"

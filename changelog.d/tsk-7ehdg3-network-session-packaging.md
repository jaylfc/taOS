# Ship NetworkManager Wi-Fi setup and safe cable handover in taos-desktop-session (tsk-7ehdg3)

## What
- Added `network-manager` and `wpasupplicant` to `taos-desktop-session` `Depends` (version `0.2.2`), so both fresh installs (`distro/setup.sh`) and existing desktops receiving a `taos-update` session update get NetworkManager.
- Shipped `/usr/lib/NetworkManager/conf.d/50-taos.conf` (non-conffile safe default) and `DEBIAN/preinst` host-aware generation of `/etc/NetworkManager/conf.d/50-taos.conf` so NetworkManager never touches an existing cable, bridge, container link or tunnel on its first start.
- Added `/usr/sbin/taos-network` (`status`, `check`, `setup`, `take-cable IFACE [--only-link]`, `undo-cable`, `undo`) with state under `/var/lib/taos/network`.
- Shipped polkit action `my.taos.network.take-cable` in `/usr/share/polkit-1/actions/my.taos.network.policy`.
- Added stubbed unit tests in `tests/test_distro_network.py` covering setup, idempotency, rollback arming/proof, stanza refusal, only-link refusal, package dependencies and updater acceptance.

## Where
- `distro/packages/taos-desktop-session/DEBIAN/control`
- `distro/packages/taos-desktop-session/DEBIAN/preinst`
- `distro/packages/taos-desktop-session/DEBIAN/postinst`
- `distro/packages/taos-desktop-session/usr/sbin/taos-network`
- `distro/packages/taos-desktop-session/usr/lib/NetworkManager/conf.d/50-taos.conf`
- `distro/packages/taos-desktop-session/usr/share/polkit-1/actions/my.taos.network.policy`
- `distro/README.md`
- `tests/test_distro_network.py`

## Why
A minimal Debian 13 desktop had no NetworkManager installed, so the top bar network menu and Settings could not manage Wi-Fi. Shipping it inside `taos-desktop-session` ensures updates reach already-installed desktops while keeping existing `ifupdown`, `systemd-networkd` and `netplan` connections intact and allowing safe, reversible cable handover for the Ethernet toggle.

## How
- By keyboard or terminal: run `taos-network check` to preview, `sudo taos-network setup` to apply, or `sudo taos-network take-cable IFACE` to move an `ifupdown` DHCP cable to NetworkManager with a 3-minute automatic rollback timer.
- From the desktop UI: the "Let taOS manage it" button runs `pkexec /usr/sbin/taos-network take-cable IFACE` through polkit action `my.taos.network.take-cable`.
- By agent: inspect read-only state via `taos-network status` or `taos-network check`; privileged cable handover remains gated by polkit `auth_admin`.

## Limits
- `take-cable` only converts `ifupdown` stanzas using `inet dhcp`, optional `mtu`, and `post-up ip addr add` extra addresses; static, bridge, VLAN, bond or custom script stanzas are refused with an explanation and no disk changes.
- `take-cable` refuses when the cable is the only working connection unless `--only-link` is supplied.

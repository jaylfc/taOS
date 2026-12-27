### Added

- `taos-desktop-session` (`0.2.2`) now depends on `network-manager` and `wpasupplicant`, so both fresh installs (`distro/setup.sh`) and existing desktops updated by `taos-update` receive working Wi-Fi management.
  - Ships `/usr/lib/NetworkManager/conf.d/50-taos.conf` (non-conffile safe default `unmanaged-devices=*,except:type:wifi`) and writes host-aware `/etc/NetworkManager/conf.d/50-taos.conf` in `DEBIAN/preinst` before `network-manager` configures and starts, keeping existing `ifupdown`, `systemd-networkd`, `netplan`, bridge, container and tunnel links untouched.
  - Adds `/usr/sbin/taos-network` (`status`, `check`, `setup`, `take-cable IFACE [--only-link]`, `undo-cable`, `undo`) with state in `/var/lib/taos/network` and polkit policy `my.taos.network.take-cable` (`/usr/share/polkit-1/actions/my.taos.network.policy`).
  - `take-cable` understands `inet dhcp`, `mtu` and `post-up ip addr add`, refuses unknown stanzas or sole-link handovers (unless `--only-link` is given), arms a 3-minute independent `systemd-run` rollback timer before switching, and cancels it only after proving address, default route and gateway reachability.
  - Keyboard/terminal: `taos-network check`, `sudo taos-network setup`, `sudo taos-network take-cable IFACE`. Agent: read-only `taos-network status` / `check`; privileged handover stays gated by polkit `auth_admin`.
  - Documented in `distro/README.md` with stubbed unit tests in `tests/test_distro_network.py`.

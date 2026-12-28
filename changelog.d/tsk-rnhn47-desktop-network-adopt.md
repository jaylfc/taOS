### Changed

- **The desktop takes over the installer's network by itself** (taos-desktop-session, `tsk-rnhn47`; desktop only, a server without the desktop and the phone are not touched).
  - What: the cable or Wi-Fi that the Debian installer set up is moved to NetworkManager without a button or a password: at the next start, at once where no connection in use can be cut (an empty port, or another connection already carries the traffic), and as the last step of a first install. The address, second addresses, DHCP client id and MTU stay as they were.
  - Where: `taos-network adopt`, `taos-network-adopt.service`, `taos-network-verify.service`, `distro/setup.sh`.
  - Why: the network menu could show a connected cable with no working switch.
  - Safety: if the new way cannot reach the gateway, or name lookup stops working, the old settings come back by themselves in the same start. `sudo taos-network undo-cable` puts them back by hand.
  - Upgrade: nothing to do. A machine whose only link is one cable changes over at its next restart.
  - Limitations: bridges, bonds, VLANs, scripts, `wpa-conf`, netplan and systemd-networkd setups are left as they are; an IPv6 address made by the machine itself may change once; moving Wi-Fi has been tested against a stand-in system only.

### Added

- **A switch for every cable port, without a password** (`tsk-rnhn47`): `taos-network port-off IFACE` and `port-on IFACE` switch a port NetworkManager cannot run, and off stays off after a restart. The person at the desktop needs no password for this or for NetworkManager's own switches. The package now depends on `pkexec` and `polkitd`. The menus' own change is a separate entry.

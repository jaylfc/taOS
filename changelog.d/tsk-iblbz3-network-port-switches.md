### Changed

- **The network menu: every cable port has its own switch** (`tsk-iblbz3`, desktop).
  - What: one row for each Ethernet port, with its state (connected with address, not connected, cable unplugged, off) and its own on/off switch. Off stays off after a restart. The "Let taOS manage it" button and every sentence about which program runs a cable or Wi-Fi are gone.
  - Where: the menu bar's network menu, the dock's quick settings and Settings > Network.
  - Why: a connected cable could show with a dead switch and a message nobody can act on.
  - How: click or press Space/Enter on a port's switch. Turning off your only connection asks first. Agents: `NmClient.ethernetPorts` and `setPortEnabled`, or `pkexec /usr/sbin/taos-network port-off IFACE` / `port-on IFACE` for a port NetworkManager does not run.
  - Saved connections: a port's switch only changes connections bound to that port (by name or hardware address). One bound to no port belongs to the port running it, and is bound to it by name when the other port would otherwise take it.
  - Upgrade: nothing to do; the old permission file is removed with the update.
  - Limitations: the switches of ports NetworkManager does not run need the matching desktop package. Without NetworkManager the cable's state is shown with no switch. The phone has its own settings and is not changed.

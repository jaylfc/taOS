### Fixed

- **Devices can reach `taos.local` again on a controller with containers or a VPN.** The controller announced every address it had over mDNS, including those of Docker and Incus bridges and VPN tunnels. A phone or laptop on the home network could pick one of those and time out, for example while pairing. It now announces only the addresses of real network cards, including a LAN bridge, bond or VLAN built on a card.
- With more than one network card, each network is told only the address of its own card. The name is checked on each new network, so another controller that already holds it there is not overwritten. A further card whose listener cannot be bound to it is left out and logged.
- A host without a network card of its own (taOS inside a container, or on macOS) announces only the address its default route leaves from, and nothing if it has no default route. On macOS with several networks this means the others are no longer announced.
- To use it: update and restart the controller. No settings change. The name you use (`taos.local` or `taos-xxxx.local`) stays the same.
- If you reached `taos.local` across a VPN or from a container on the controller host, use the controller's address for that network instead.
- Known limitation: an address that changes while the controller is running is not picked up until it restarts.

# The desktop's network: cable ports and who runs them

On a taOS desktop NetworkManager runs every network port. The installer's settings (`/etc/network/interfaces`) are moved
to it by `taos-network adopt`: at the start of the computer, live where no connection in use can be cut, and as the last
step of a first install. If the new way cannot reach the gateway, the old settings come back by themselves.

Every cable port has its own switch; off stays off after a restart. The person at the desktop needs no password.

- A port NetworkManager runs: switch it with NetworkManager (`nmcli device disconnect PORT`, then
  `connection.autoconnect no` on its profile).
- A port it cannot run (a bridge-like or scripted configuration): `pkexec /usr/sbin/taos-network port-off PORT`, and
  `port-on PORT`. Real cable ports only; every call is logged under `taos-network` in the journal.
- Root only: `taos-network status`, `check`, `undo-cable [PORT]` (puts the old settings back and keeps them).

Ask the person before turning off the only working connection.

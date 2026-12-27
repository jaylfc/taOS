# Honest network status and Ethernet on/off switch in bar menu and Settings (tsk-2sdzp6)

## What
- Fixed `NmClient` and `Network` status truth (NET-01):
  - When NetworkManager is absent, checks `/sys/class/net/*/wireless` (with test root prefix) and reports `"Wi-Fi is not set up on this computer yet. Run the taOS update to finish it."` when an adapter exists or `"This computer has no Wi-Fi adapter"` when none exists.
  - Added `NmClient.reason` (`ok`, `service_missing`, `no_adapter`, `hardware_off`, `off`, `unmanaged`) and `switchEnabled`.
  - Settings `NetworkPage.qml` now displays `wifiMessage` directly, keeping the Wi-Fi switch visible and disabled when the hardware switch is off or Wi-Fi is unmanaged (state 10) in both `NetworkPage.qml` and `NetMenu.qml`.
  - Tracked all wired Ethernet devices instead of only the first; connected ports win over unplugged ports, removed devices are forgotten, and unmanaged cables (state 10) read from `/sys` so `kind()` and `ethernetText` never report offline on an active cable.
- Added an Ethernet on/off switch in `NetMenu.qml` and `NetworkPage.qml` (and `network.ethernet` in Settings catalog for agent/deep-link parity):
  - Turning off sets `connection.autoconnect=false` on wired profiles and calls `Device.Disconnect` so Ethernet stays off after restart.
  - Turning on sets `connection.autoconnect=true` and calls `ActivateConnection` (or `AddAndActivateConnection` when no saved wired profile exists).
  - Switch state always comes from NetworkManager; D-Bus refusals revert the switch and display the reason in plain words.
  - Turning off when Ethernet is the only working connection prompts `"This is your only connection. Turn it off?"`; turning on never prompts.
  - Unmanaged cables disable the switch, show `"The cable is managed by another program on this computer"`, and offer `"Let taOS manage it"` running `pkexec /usr/sbin/taos-network take-cable IFACE`.

## Where
- `native/shell/bar/src/network.{h,cpp}`
- `native/shell/bar/src/nmclient.{h,cpp}`
- `native/shell/bar/qml/MenuSwitch.qml`, `native/shell/bar/qml/NetMenu.qml`
- `native/shell/bar/tests/fakenm.h`, `test_network.cpp`, `test_nmclient.cpp`
- `native/apps/settings/qml/NetworkPage.qml`, `native/apps/settings/src/catalog.cpp`
- `native/shell/README.md`, `native/apps/settings/PARITY-settings.md`

## Why
On a desktop with a Wi-Fi adapter but without NetworkManager installed, the menu previously showed false "not available" text, hid the Wi-Fi switch on hardware-off as "no Wi-Fi", ignored secondary wired ports, reported unmanaged cables as offline, and lacked an Ethernet on/off toggle.

## How
- By keyboard: open the top bar network menu (Tab/arrow keys, Space/Enter on switches and buttons, Escape to close) or open Settings > Network (`taos-settings --section network --setting network.ethernet`).
- By agent: deep-link `taos-settings --section network --setting network.ethernet`, or use `NmClient` properties/invokables (`ethernetEnabled`, `setEthernetEnabled`, `confirmEthernetOff`, `cancelEthernetOff`, `takeOverEthernet`) matching the Wi-Fi switch surface.

## Limits
- Taking over an unmanaged cable requires polkit administrator authentication (`my.taos.network.take-cable`) and is provided by `taos-network` in `taos-desktop-session`.
- All unit tests run against `tests/fakenm.h` on a private D-Bus session; no real NetworkManager or radio is touched in tests.

### Fixed

- Honest network status in `NmClient`, `Network`, `NetMenu.qml` and Settings `NetworkPage.qml` (`tsk-2sdzp6`):
  - When NetworkManager is absent, checks `/sys/class/net/*/wireless` (with test root prefix) and reports `"Wi-Fi is not set up on this computer yet. Run the taOS update to finish it."` when an adapter exists or `"This computer has no Wi-Fi adapter"` when none exists. Adds `NmClient.reason` (`ok`, `service_missing`, `no_adapter`, `hardware_off`, `off`, `unmanaged`) and `switchEnabled`.
  - Settings `NetworkPage.qml` now shows `wifiMessage` directly, keeping the Wi-Fi switch visible and disabled when the hardware switch is off or Wi-Fi is unmanaged (state 10) in both `NetworkPage.qml` and `NetMenu.qml`.
  - Tracks all wired Ethernet ports (connected port wins, removed ports are forgotten) and reads `/sys` when a cable is unmanaged (state 10) so a live cable never reads as offline.

### Added

- Ethernet on/off switch in the top bar network menu (`NetMenu.qml`), Settings > Network (`NetworkPage.qml`), and Settings catalog (`network.ethernet`):
  - Turning off sets `connection.autoconnect=false` on wired profiles and calls `Device.Disconnect` so Ethernet stays off after restart; turning on sets `autoconnect=true` and activates (or adds and activates) the wired profile.
  - Switch state always comes from NetworkManager; D-Bus refusals revert the switch and display the reason in plain words.
  - Turning off when Ethernet is the only working connection asks `"This is your only connection. Turn it off?"`; turning on never asks.
  - Unmanaged cables disable the switch, show `"The cable is managed by another program on this computer"`, and offer `"Let taOS manage it"` running `pkexec /usr/sbin/taos-network take-cable IFACE`.
  - Keyboard: top bar network menu (Tab/arrows, Space/Enter, Escape) and Settings (`taos-settings --section network --setting network.ethernet`). Agent: deep link `--setting network.ethernet` and `NmClient` Ethernet properties/invokables matching Wi-Fi.
  - Documented in `native/shell/README.md` and `native/apps/settings/PARITY-settings.md`; covered by `test_network`, `test_nmclient` (against `tests/fakenm.h`) and `tst_settings`.

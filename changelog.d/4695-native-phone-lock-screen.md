### Added

- Phone lock screen for the native session on KWin: the taOS clock, tabs and PIN keypad, installed as the shell package `org.taos.mobileshell`. It is used only where the phone session applies `share/profiles/mobile/plasmashellrc`; desktops are unchanged, and removing the `ShellPackage` key goes back to the stock lock screen. Only a successful system sign-in check unlocks it. Known limitation: weather, agents, alerts, stats and the torch are expected to stay hidden on a real phone until the lock screen gets a local data source.

### Fixed

- **Cluster is part of the desktop again**: the native Cluster app was built but left out of the install package, so a new installation had no Cluster in the launcher, and a Cluster pinned to the Dock stayed invisible. The installer now takes its list of apps from their desktop files, so every app that is built is installed. A desktop that is already installed gets Cluster with its next update.

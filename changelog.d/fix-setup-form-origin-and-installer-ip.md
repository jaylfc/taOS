### Fixed

- Fresh installs: first-run setup and login HTML forms now submit successfully in browsers that send `Origin: null` under a `no-referrer` policy (HTML pages use `same-origin`, and `Origin: null` is accepted when `Sec-Fetch-Site: same-origin` proves the submit came from this page).
- Installer: the completion summary prints the default-route LAN address instead of a Docker/Incus bridge IP, so the Web UI URL it shows is reachable from other machines.

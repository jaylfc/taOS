### Fixed

- Fresh installs: first-run setup and login HTML forms now submit successfully in browsers that send `Origin: null` under a `no-referrer` policy (HTML pages use `same-origin`, and `Origin: null` is accepted when `Sec-Fetch-Site: same-origin` proves the submit came from this page).
- Installer: the completion summary prints the default-route LAN address instead of a Docker/Incus bridge IP, so the Web UI URL it shows is reachable from other machines.
- Desktop rebuilds: the systemd rebuild path now builds into a staging directory and swaps it into `static/desktop` atomically, so `/desktop` no longer returns 404 while vite runs.
- Desktop dependencies: the installer and rebuild script use `npm ci` (with a lockfile-restoring fallback) and record the lockfile hash, so `package-lock.json` is not left dirty and the SPA is not rebuilt on every service restart.
- Installer: a failed desktop build now points at the build output (compiler error or OOM) instead of assuming it was always out of memory.
- Login/setup pages declare `/static/favicon.ico` so browsers stop requesting the auth-gated `/favicon.ico` and logging a 401.
- Installer: a verified prebuilt desktop bundle now writes the source-tree provenance marker, so the rebuild service skips an unnecessary post-install rebuild.

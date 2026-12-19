### Fixed

- Fresh installs: first-run setup and login HTML forms now submit successfully in browsers that send `Origin: null` under a `no-referrer` policy (HTML pages use `same-origin`, and `Origin: null` is accepted when `Sec-Fetch-Site: same-origin` proves the submit came from this page).
- Installer: installs `gnupg` before the NodeSource key check so a minimal Debian/Ubuntu box no longer exits silently during Node 22 setup; the completion summary also prints the default-route LAN address instead of a Docker/Incus bridge IP.
- Desktop rebuilds: local SPA builds use `npm ci` and build into a staging directory that is swapped into `static/desktop` atomically, so `/desktop` stays available during rebuilds and a rebuilt source tree no longer triggers a rebuild on every service start.
- Login/setup pages declare `/static/favicon.ico` so browsers stop requesting the auth-gated `/favicon.ico` and logging a 401.
- Installer: a verified prebuilt desktop bundle now writes the source-tree provenance marker, so the rebuild service skips an unnecessary post-install rebuild.

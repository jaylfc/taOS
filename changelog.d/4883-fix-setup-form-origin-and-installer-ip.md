### Fixed

- Fresh installs: first-run setup and login HTML forms now submit successfully in browsers that send `Origin: null` under a `no-referrer` policy (HTML pages use `same-origin`, and `Origin: null` is accepted when `Sec-Fetch-Site: same-origin` proves the submit came from this page).
- Installer: the completion summary prints the default-route LAN address instead of a Docker/Incus bridge IP, so the Web UI URL it shows is reachable from other machines.
- Desktop rebuilds: the installer and the rebuild service script now build the local SPA into a staging directory and swap it into `static/desktop`, so `/desktop` stays available while those rebuilds run and an interrupted swap restores the previous bundle. A plain `cd desktop && npm run build` still writes in place.
- Desktop dependencies: the installer and rebuild service script use `npm ci` (with a lockfile-restoring `npm install` fallback that does not record dependency reuse), the shell records `package.json` + `package-lock.json` only after a successful `npm ci`-based build, and the helper git commands respect checkout ownership — so `package-lock.json` is not left dirty and the SPA is not rebuilt on every service restart.
- Installer: a failed desktop build now points at the build output (compiler error or OOM) instead of assuming it was always out of memory.
- Login/setup pages declare `/static/favicon.ico` so browsers stop requesting the auth-gated `/favicon.ico` and logging a 401.

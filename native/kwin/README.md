# native/kwin: the taOS desktop session on KWin

The files of the KWin session that were hand-placed under `/opt/taos/kwin` on the first desktop
machine, brought into the repository as they run there (no behaviour change). KWin itself is the
distribution's own `kwin-wayland` package (GPL-2.0-or-later, a dependency, never bundled or patched).

| Directory | What it is |
|---|---|
| `session/` | `taos-kwin-session` (starts KWin, then the shell), its inner program, the defaults seeder, the display apply script, the monitor wake script, the login entry |
| `bridge/` | the window bridge (`taos-kwin-bridge` daemon, `bridge.js` KWin script) and the `swaymsg` stand-in for old callers. The screenshot verbs refuse a locked session with a clear "screen is locked" answer instead of calling Spectacle, which hangs on KWin's refused capture request |
| `profiles/desktop/` | KWin defaults (seeded into the person's config, missing keys only), the key table, the shell component list |
| `decoration/` | the taOS title bar (plain QML for KWin's Aurorae loader) |
| `lock/` | the taOS lock screen, in the path kscreenlocker reads (it borrows a Plasma shell package name), plus its Qt Quick Test (`lock/tests/`, registered as the `lockscreen-unlock-order` ctest) that pins the Plasma 6 unlock order |
| `grants/` | what KWin needs to find installed apps and their permissions: the minimal application menu, the Spectacle definitions and defaults, and `distribution-deps.list`: the programs the distribution provides that a grant may Exec while the bundle does not ship them (Spectacle, installed by the session package and the netinst first boot). `check-static.sh` accepts a grant whose program is in that list even when the install root does not have it; anything neither shipped nor declared still fails |
| `wallpaper/` | the wallpaper launcher for the "desktop" layer |
| `swaybg/` | recipe, patch and licence of the wallpaper layer binary. The binary is never committed: `swaybg/build.sh` builds it |
| `manifest/` | `host-listing.tsv`: the read-only listing (mode, sha256, link targets) of the hand-placed tree; `deliberate-differences.tsv`: every way the repo install differs, with the reason |
| `layout.tsv`, `install.sh`, `check-static.sh` | repo path to install path; `install.sh --destdir DIR` installs into `DIR/opt/taos/kwin`; `check-static.sh` is the check `native/install-desktop.sh` runs before installing |
| `tests/` | the manifest test, the grants test, the hygiene test |

## Tests

    native/kwin/tests/check-manifest.sh     install into an empty root; must equal the host listing minus the written differences
    native/kwin/tests/test_grants.sh        no restricted KWin interface is granted to an interpreter, shell or relative path
    native/kwin/tests/test_repo_hygiene.sh  no compiled binary, backup, home path, address or private name in the tree
    native/kwin/tests/test_static_check.sh  the static check the desktop installer runs (native/kwin/check-static.sh)
    native/kwin/tests/test_session_close.sh verifies taos-kwin-session asks open windows to close before tearing down the session

Not here yet (spec tasks T1 and T5): the headless KWin harness and the session smoke test that needs it.

## Not imported on purpose

Editing backups (`*.bak-*`) and Python caches from the first host: left out of the listing when it was
taken. Two files that ARE in the listing are not installed, and `manifest/deliberate-differences.tsv`
says why: `bin/taos-session-select` (it chose between sway and KWin; the login now starts
`taos-kwin-session` directly) and the compiled `bin/taos-kwin-swaybg` (built by `swaybg/build.sh`).
`swaybg/build.sh` has been checked as far as the pinned download and the patch, not built end to end
(no meson on the machine this was written on).

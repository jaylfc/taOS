# Native CI

`.github/workflows/native.yml` runs on every pull request to `native`, because the branch requires its jobs and
a build started by hand does not count for a pull request. On pushes to `native` it runs when `native/`, `distro/`,
`shared/scene/` or the workflow changes.

| Job | What it does |
|---|---|
| toolchain | Qt 6.12.1 with aqtinstall (`install-qt.sh`, including the `qtshadertools` module so the build has `qsb`), LayerShellQt built from pinned source (`build-layershell.sh`: Ubuntu has no usable LayerShellQt and its extra-cmake-modules is too old). The sources come from KDE's mirror on GitHub, or else from KDE's own server, and only the pinned commits are built. Cached. A cache that has `qmllint` but not `bin/qsb` gets only that module. `qsb` is a build tool and is not part of the bundle. |
| lint | `check_tokens.py` (no new hard-coded colours) and `qmllint.sh` (errors fail, warnings are reported). |
| kwin-component | The KWin session files: manifest, grants, hygiene, static check, the phone session with stub programs, the window rule against a stub of KWin's script API, the desktop installer and session package. |
| kwin-window-fit | In a `debian:trixie` container: the window rule in a real KWin 6 on virtual outputs, with a test client and Chromium (`kwin/tests/window-fit/`); a missing KWin or Chromium fails it. |
| rust | `cargo test --workspace` in `native/`. |
| input-e2e | Installs sway and foot and runs `cargo test -p taos-input -p taos-cast` (including the SIGKILL watchdog tests and the node interop test) with `TAOS_E2E=1` (private headless sway, pixman; a missing tool fails). |
| stream-e2e | Installs sway and the GStreamer development packages and runs `cargo test -p taos-stream --features media` with `TAOS_E2E=1` (restore after stop, SIGTERM and kill -9, the paired and unpaired offer checks; the capture child is a stub). The browser check (`stream/tests/browser/`) needs Playwright WebKit, PipeWire and `wf-recorder`, so it is run by hand, see `stream/README.md`. |
| shell | Builds `native/shell`, runs its ctest tests offscreen. |
| apps | Closes `apps-part`, four machines side by side that each build `native/qt`, `native/apps`, `native/apps/activity`, `native/apps/settings`; green only when all four are. Three of them run a third of the ctest tests each (`PART=1/3 ctest-halves.sh`), offscreen, in two halves side by side (own runtime, config, cache, data and temp folders per half; a share fails unless each of its tests ran; `test_ctest_halves.py` proves that the shares together are every test once). The fourth renders screenshots of every app, three apps at a time (`shots.sh`) and uploads them as the `native-screenshots` artifact. Look at it before you ask for review and attach the relevant images to your PR. |
| apps-musl-aarch64 | Compiles the same four trees as `apps` in an `alpine:edge` container on an arm64 runner (musl, aarch64: what the phone runs, postmarketOS). Compile only; the tests run in `apps`. |
| native-bundle | Builds the desktop bundle, adds the build machine's libraries Debian 13 has no package for (`bundle-distro-libs.sh`) and runs `check-bundle-libs.py` and `check-bundle-components.py` (every component the KWin session starts, the overview desktop among them, is in the archive, and every app with a desktop file, `taos-piece-host` for the wallpaper, and no program built for the tests only) on the archive. Runs on pull requests too and uploads the archive as the `native-bundle` artifact. |
| native-bundle-publish | Only on the `native` branch: `publish-native-bundle.sh` publishes that artifact, with the source archives it names, to `native-latest` and `native-<sha>`. |

## The attested release (what a desktop will install)

`native-bundle` also builds `taos-desktop-session` with a per-run version (`+r<run number>`).
`native-bundle-publish` writes `update-manifest.json` (`update_manifest.py`: commit, run number, release tag,
Qt version, SHA-256 of the bundle and of the session package, the changes in plain words from `changelog.d`)
and, for a merge commit pushed to `native` only, attests it with `actions/attest-build-provenance` (a GitHub
build attestation; no key is stored). The attestation is published as `update-manifest.sigstore.json`. A
direct push, a squash or rebase merge, or a manual run publishes the bundle but no attestation, and leaves the
previous verified manifest on `native-latest`, so no desktop is offered that build. Merge pull requests to `native`
with a merge commit; a push that stays unsigned puts a warning on its run. This guard is against accidents: someone who can push to `native` can also edit the
workflow. Branch protection with required checks is what narrows that.

## Libraries in the bundle

Every library a bundle file needs is either found through that file's RUNPATH inside the bundle, or listed in
`runtime-libs.list` as a soname with the Debian 13 package that provides it. `check-bundle-libs.py` fails on anything
else, including a RUNPATH that points into a build tree. It never searches the machine it runs on, so a library only
the runner has does not count. Run it on any bundle: `python3 native/ci/check-bundle-libs.py <archive or unpacked root>`.

When you link a new library:

1. Carry it. Requiring a new Debian package instead stops updates: with nobody signed in, the updater starts every
   program of the new version BEFORE it installs the new session package, so on a desktop without that library the
   update is refused. `test_no_new_package_is_required` holds the list as it is.
2. Pass it to `bundle-distro-libs.sh` in the workflow, which copies it with its licence texts and source
   versions into `/opt/taos/apps/lib` and `/opt/taos/apps/licenses`, and check its licence in `native/THIRD-PARTY.md`.

Libraries opened by name at run time (dlopen) are not visible to the check: list them by hand.

Qt Shader Tools is not a runtime library. `install-qt.sh` installs it so the build can compile shaders, and `runtime-libs.list` does not name it: the bundle ships compiled `.qsb` files, not the compiler.

## Source of the GPL libraries

The bundle carries libzim (GPL), so its source is offered beside it. `bundle-distro-libs.sh` downloads the source
package of exactly the installed version (`fetch-source.sh`, checked against the `.dsc` sums), packs our build scripts,
and names every file with its SHA-256 in `opt/taos/apps/licenses/SOURCES.txt`. `publish-native-bundle.sh` reads that
list from inside the archive and refuses to publish anything unless every file is there and matches; sources are
uploaded first, to both releases. Every pull request runs it as a dry run (`PUBLISH_DRY_RUN=1`). A new carried source
package stops the build until its licence and source are decided in `bundle-distro-libs.sh`.

## Tokens gate

Colours come from the Style/Look tokens. `check_tokens.py` counts colour literals per QML file and fails when a
file has more than its entry in `tokens-baseline.json`. The baseline holds the violations that existed when the
gate was added (shell glass and avatar files); fixing some never fails, and lowers the number when you run
`native/ci/check_tokens.py --update`. Never raise a baseline to get a PR through; add a token instead.

## Documented skips

* `native/check.sh` fmt, clippy and the Rust 1.85 MSRV build (CI runs `cargo test` on stable only).
* The sway based end to end scripts in `native/shell/tests/e2e-*.sh` and `native/compositor/` (they need a headless
  sway and grim, a different image). Run them on a desktop host.

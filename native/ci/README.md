# Native CI

`.github/workflows/native.yml` runs on pull requests to `native` and pushes to `native`
(only when `native/` or the workflow changes).

| Job | What it does |
|---|---|
| toolchain | Qt 6.12.1 with aqtinstall (`install-qt.sh`), LayerShellQt built from pinned source (`build-layershell.sh`: Ubuntu has no usable LayerShellQt and its extra-cmake-modules is too old). Cached. |
| lint | `check_tokens.py` (no new hard-coded colours) and `qmllint.sh` (errors fail, warnings are reported). |
| kwin-component | The KWin session files: manifest, grants, hygiene, static check, the phone session with stub programs, the window rule against a stub of KWin's script API, the desktop installer and session package. |
| kwin-window-fit | In a `debian:trixie` container: the window rule in a real KWin 6 on virtual outputs, with a test client and Chromium (`kwin/tests/window-fit/`); a missing KWin or Chromium fails it. |
| rust | `cargo test --workspace` in `native/`. |
| input-e2e | Installs sway and foot and runs `cargo test -p taos-input -p taos-cast` (including the SIGKILL watchdog tests and the node interop test) with `TAOS_E2E=1` (private headless sway, pixman; a missing tool fails). |
| stream-e2e | Installs sway and the GStreamer development packages and runs `cargo test -p taos-stream --features media` with `TAOS_E2E=1` (restore after stop, SIGTERM and kill -9, the paired and unpaired offer checks; the capture child is a stub). The browser check (`stream/tests/browser/`) needs Playwright WebKit, PipeWire and `wf-recorder`, so it is run by hand, see `stream/README.md`. |
| shell | Builds `native/shell`, runs its ctest tests offscreen. |
| apps | Builds `native/qt`, `native/apps`, `native/apps/activity`, `native/apps/settings`; runs their ctest tests offscreen; renders screenshots of every app (`shots.sh`) and uploads them as the `native-screenshots` artifact. Look at it before you ask for review and attach the relevant images to your PR. |
| apps-musl-aarch64 | Compiles the same four trees as `apps` in an `alpine:edge` container on an arm64 runner (musl, aarch64: what the phone runs, postmarketOS). Compile only; the tests run in `apps`. |

## Tokens gate

Colours come from the Style/Look tokens. `check_tokens.py` counts colour literals per QML file and fails when a
file has more than its entry in `tokens-baseline.json`. The baseline holds the violations that existed when the
gate was added (shell glass and avatar files); fixing some never fails, and lowers the number when you run
`native/ci/check_tokens.py --update`. Never raise a baseline to get a PR through; add a token instead.

## Documented skips

* `native/check.sh` fmt, clippy and the Rust 1.85 MSRV build (CI runs `cargo test` on stable only).
* The sway based end to end scripts in `native/shell/tests/e2e-*.sh` and `native/compositor/` (they need a headless
  sway and grim, a different image). Run them on a desktop host.

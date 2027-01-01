### Added
- Worker AppImage packaging pipeline (#207, tsk-lktbg3): the worker can now be
  packaged as a single-file AppImage that runs on older distributions without
  resolving system dependencies. New `.github/workflows/worker-appimage.yml`
  builds on the glibc 2.28 floor (AlmaLinux 8 / manylinux_2_28,
  `quay.io/almalinux:8`) per Jay's 2026-12-09 verbatim constraint, with x86_64
  as the first matrix leg and arm64 running only after x86_64 is green; every
  action is SHA-pinned. `scripts/build-worker.sh` gains an `appimage` target
  (linuxdeploy) that checks the build base BEFORE building and fails loudly if
  it is not the glibc 2.28 floor. `docs/superpowers/specs/2026-04-14-worker-appimage-design.md`
  marked implemented with the base correction noted. README gains AppImage
  install instructions. `tests/test_worker_appimage.py` pins the contract
  (appimage target exists, build base is glibc 2.28, workflow sequenced
  x86_64-first, actions SHA-pinned, fail-loudly guard). Scope: no self-update
  (AppImageUpdate), install-worker.sh default path unchanged.

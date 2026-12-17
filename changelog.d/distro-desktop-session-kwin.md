### Changed

- `taos-desktop-session` 0.2.0 runs the taOS desktop on KWin instead of sway. It depends on KWin and its tools, not on sway, swaybg or foot, so removing a terminal can no longer remove the package. The session files come from `native/kwin`, staged into the package by `distro/build-debs.sh`, and the package now owns the greeter wrapper and the session entry.
- The package never removes the greetd drop-in on upgrade, reinstall or removal (0.1.0 removed it on removal, which nearly cost a machine its login). Upgrading from the sway package removes the old sway conffiles properly and keeps what is left in `/var/backups`; a machine whose files were put back by hand upgrades without prompts.
- `native/install-desktop.sh` and `native/install-update.sh` no longer take `--sway`; they check the KWin component statically instead of validating a sway config. Build directories with spaces in their names are no longer split into words.

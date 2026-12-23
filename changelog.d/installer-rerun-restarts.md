### Fixed

- Installer: running `install-server.sh` or `install-worker.sh` again on a machine where taOS is already running now restarts the service, so the updated code takes effect straight away. Before this, the files were updated but the old version kept running until a manual restart, which meant re-running the installer did not clear the "cross-site request refused" error on the first-run setup page.

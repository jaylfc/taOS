### Added
- Added `tinyagentos/scripts/install_kilo.sh`: per-agent Kilo CLI install (pinned @kilocode/cli, Node 22 only when missing or older than 20, git-initialised /root/kilo-work workspace, loopback-only kilo-serve.service on port 5899, framework.version marker).
- Added `tests/test_kilo_install.py` pinning the installer existence, version pin, loopback bind, bash syntax, and the no-secrets rule.

### Changed
- The `kilo` framework entry now describes both uses (a per-agent Kilo CLI container with its own Kilo account, and the taOS Agent harness signed in with a `kilo_api_key` secret) and carries a Container shell shortcut so `kilo auth login` can be run inside a deployed agent container.
- Added `tests/test_kilo_framework_entry.py` pinning the shortcut, the dual-use description, and the unchanged system-harness kilo resolution.

### Fixed

- Updater self-restart without a service manager re-execs `python -m tinyagentos` (module form) instead of `tinyagentos/__main__.py` as a script, so the package's own `secrets.py` no longer shadows the stdlib `secrets` module and the restarted process no longer crashes at import.

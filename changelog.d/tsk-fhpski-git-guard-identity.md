### Fixed
- Remove hardcoded maintainer name and email from `kilo_agent/git_guard.py`: owner identity is now read from ``KILO_GUARD_OWNER_NAME`` and ``KILO_GUARD_OWNER_EMAIL`` environment variables at provision time instead of being literals baked into every container image

### Fixed
- Readonly bind mounts now work correctly across all container backends (LXC, Docker, Apple, Native).
- Mount specifications are normalized in a shared helper (`tinyagentos.containers.bind_mounts`) that accepts 2-tuples `(host, container)`, 3-tuples `(host, container, readonly)`, and dicts with `source`/`host_path`, `path`/`container_path`, `readonly`, `shift`.
- Readonly mounts without a host path are rejected at install time with a clear error.
- The LXC installer resolves manifest mount names to host paths via the per-install `host_mounts` mapping and validates all mounts before container creation.
- Manifest schema now rejects extra fields on mount entries (`additionalProperties: false`); only `name`, `path`, `readonly` are accepted.

### Notes
- No install route currently passes `host_mounts` or `host_uid`; the feature is wired but not yet exposed to users.

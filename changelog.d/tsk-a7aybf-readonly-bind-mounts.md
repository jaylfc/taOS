### Added

- Container apps can declare mounts in the manifest by name and container path
  (e.g. `models: /run/media/jay/models/llm, readonly`), with the host path
  supplied per-install (catalog manifest carries no host paths).
- Mounts support `readonly=true`, mapping to Incus disk devices with
  `readonly: "true"`.
- The generated device carries the `raw.idmap`/`shift` setting for uid mapping,
  allowing non-root services to read host files owned by the installing user.

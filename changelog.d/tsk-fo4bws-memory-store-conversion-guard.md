### Fixed

- Added memory store format guard that prevents starting a newer memory service on an old-format store. The guard probes the store format at app startup and during local taOSmd updates and refuses with a plain user message when the store is newer (or the format is unknown). An older/legacy store (exit 10) is served as is and is never converted on open. Conversion is an explicit, confirmed action only (`POST /api/settings/memory-store/convert` with `confirm: true`), never automatic.

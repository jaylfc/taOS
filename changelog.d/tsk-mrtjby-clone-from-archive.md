### Added

- Cloning an archived agent (`POST /api/agents/{name}/archive/{id}/clone`) now produces an independent new identity: a fresh system id, a fresh `<name>-clone` slug, and a memory database copied to a new index rather than shared or symlinked, with `cloned_from_archive_id` / `cloned_from_name` links back to the source and the source archive left intact (jaylfc/taOS#126).

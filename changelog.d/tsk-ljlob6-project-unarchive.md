### Added

- An archived project can be brought back. `POST /api/projects/{project_id}/unarchive` makes it active again, with its cards, files and channels as they were. The owner of the project or an administrator can do this; anyone else gets "not found". A project that is not archived, or that was deleted, answers 409 and stays as it is.

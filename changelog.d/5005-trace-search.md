### Added

- **Search what your agents did**: `taosctl observatory search "text"` and `GET /api/trace/search` look through the recorded steps of all your agents at once, newest first, and can show only failures (`--errors-only`). You find only agents you may read. On a small computer with months of records a search stops after a while, says so, and can go on from there. A record that cannot be read is named in the answer.

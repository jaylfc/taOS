### Added

- **The same failure, once**: `taosctl observatory failures` and `GET /api/trace/failures` group the failures of all your agents by kind, tool and what went wrong, with a count, the agents it hit, when it was first and last seen, and example records. Copies that differ only in a number, an address, a path or a time are one group. On a small computer with months of records a scan stops after a while, says so, and can go on from there; the command adds the counts up for you. A record that cannot be read is named in the answer.

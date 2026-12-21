# Library items

Each item is owned by whoever added it (`library_items.user_id`); a per-agent
local token acts for the agent's owner. Admin sessions, the host token and a
single-password owner see and manage every item, including storage locations.

A member (or agent token):

- lists, opens, reprocesses, downloads and deletes only their own items; any
  other id answers `404`, the same as an unknown one;
- gets jobs (and retry) for their own items only;
- gets `GET /api/library/usage` counted over their own items (`cap_bytes` and
  `paused_at_cap` stay library-wide);
- never gets a storage location: `storage_path`, `download_path` and artifact
  `path` are empty (a web address in `path` is kept), and file locations inside
  `meta_json` and job errors read `[file]`.

Items added before ownership was recorded have an empty owner: admins only.
Source rules and library settings are still library-wide.

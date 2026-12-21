### Changed
- Library (desktop, mobile and `/api/library/*`): each item now belongs to the
  person who added it. A member lists, opens, processes, downloads and deletes
  only their own items, and jobs and storage usage are counted the same way; a
  per-agent token acts for the agent's owner. Members are no longer shown where
  files are stored. Admins and the host token see and manage everything, as
  before. Source rules and Library settings remain library-wide.
  Upgrade: the database gains an owner column automatically on first use, with
  nothing to run. Items added before this update have no recorded owner, so only
  admins see them, including items a member added earlier. There is no sharing
  or reassignment of Library items yet. Rolling back to an earlier version
  keeps the data readable.

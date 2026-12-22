### Changed
- Library (desktop, mobile and `/api/library/*`): each item now belongs to the
  person who added it. A member lists, opens, processes, downloads and deletes
  only their own items, and jobs and storage usage are counted the same way; a
  per-agent token acts for the agent's owner. Members are not shown where files
  are stored. Admins and the host token see and manage everything, as
  before.
- Library items and totals are kept per member. The sizes a member sees (storage
  view, download status, paused downloads) count only their own items; the
  storage cap and whether it is reached still apply to the whole Library, and
  pause messages no longer quote sizes. Admins see the whole.
- Breaking: Library source rules can only be changed by an admin, like Library
  settings. `POST` and `DELETE /api/library/rules` answer 403 to members and
  agent tokens, which can still read the rules. In the app, members see rules
  and settings read-only, with a note saying so. The owner of a
  single-password install counts as an admin for both, so that owner can now
  also save the quality and storage cap.
- Breaking: what you lose as the owner. Your own agents no longer see Library
  items added before this update: a per-agent token sees only the items of the
  agent's owner, and older items have none. There is no way yet to assign them
  to a person or an agent. On a single-password install agents have no owner
  account, so they lose the Library entirely: they cannot list or open any
  item, old or new.
- Each download and video thumbnail now goes in a folder for its item. Existing
  libraries are not moved: a file two items share is kept until the last of
  them is deleted. Reprocessing an item now also clears its downloaded state;
  download it again if you want the media back.
- Upgrade: the database gains an owner column automatically on first use, with
  nothing to run. Items added before this update have no recorded owner, so only
  admins see them, including items a member added earlier. There is no sharing
  or reassignment of Library items yet. Rolling back to an earlier version
  keeps the data readable. Source rules saved before this update stay active,
  whoever added them: admins should look through them once.

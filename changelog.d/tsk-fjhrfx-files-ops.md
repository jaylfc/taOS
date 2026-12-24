### Added
- Native apps can now move file bytes with the signed-in session: upload a local file into a workspace, agent or
  project folder, and download a file (or any controller path under /api/) to a chosen place. A download never
  replaces an existing file unless asked, and a broken or cancelled transfer leaves nothing behind. Used by the
  Projects Files tab. No upload progress yet.
- Qt apps get `Taos::Files` (list, upload, download, new folder, move to trash, trash list, restore, size totals).
  Agents keep using the controller's file routes directly; nothing about their access changed.

### Fixed
- A folder watch opened by a native app no longer reconnects every minute while the folder is unchanged.

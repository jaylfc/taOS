### Added
- The native Projects app has a Files tab. It lists a project's folders and files with size and time, sorts by name,
  size or date, shows where you are as a breadcrumb, and updates by itself when agents write files. If the folder
  you are in is removed it moves you up and says so. On a phone there is a Back button beside the breadcrumb.
- Keys: arrows, Home, End, Page Up and Page Down move; Return opens; Backspace or Alt+Up goes up.
- `taos-projects --project <id> --file <path>` opens the tab at that file. Agents use the controller's
  `/api/projects/{slug}/files` routes with the `files_read` grant.
- Not yet: making folders, deleting, uploading, downloading, thumbnails and review states. Pictures and other
  non-text files cannot be opened yet.

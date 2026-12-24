# Projects: Files tab

The project's files, live. `src/filesengine.*` holds the folder, the rows, the watch, sorting and selection;
`FilesTab.qml`, `FileList.qml`, `FileRow.qml` and `Breadcrumb.qml` show them. The files routes take the project slug.
The rules every tab follows are in [native/README.md](../../../README.md#projects-tabs).

## Browse

- Folders first, then files: name, size, changed. The column headings sort (name A to Z, size and date largest and
  newest first; press again to turn round). The foot says how many files the whole project has and their size.
- The breadcrumb goes back up. The folder shown is watched: it updates by itself and keeps the selection and the
  place scrolled to. A folder that vanishes moves you to the nearest one left, and says so. Nothing is asked or
  watched while another tab shows.
- **Keys:** arrows, `Home`, `End`, `PageUp`, `PageDown` move; `Return` opens; `Backspace` or `Alt+Up` goes up.
- `--file <path>` (relative to the project's files) opens that file's folder, selects it and opens it (a folder is entered).
- Routes: `GET /api/projects/{slug}/files`, `.../files/watch`, `.../stats`.
- A file name is checked before use (one path segment, never `.` or `..`); the server's `path` field is not used.

**Parts** (`FileActions`, `UploadArea`, `FileGrid`, `FileOpener`, `DocView`): loaded by `FilesTab.qml`, used once
they say `ready`. Each is given `engine`, `context`, `narrow`, `active` and `entry` (the selected row). A part that
opens files also has `handles(entry)`, `open(entry)` and `shown`, and covers the page while shown.

| Web (`FilesApp.tsx`) | Native | Note |
|---|---|---|
| List with size and date | yes | plus sorting |
| Grid with picture thumbnails | no | Grid card |
| Live updates | yes | |
| New folder, delete, trash, rename | no | Actions card |
| Upload, drag and drop | no | Upload card |
| Download, open picture | no | Download card |
| Read documents | yes | text and markdown; pictures not yet |
| Review state badges | no | Review card |

Tests: `tests/tst_projects_files.cpp` (`ctest -R apps_tst_projects_files`) against `tests/fake_files.py`.
`TAOS_FILES_SHOTS=<dir>` saves pictures.

## Actions

The following actions are available in the Files tab:

**New folder** (`Ctrl+Shift+N`): Creates a new folder in the current project's files.
- Validates the name: must not be empty, must not start with `/` or be `.` or `..`
- Checks the listing for the name first, because the route answers OK for a folder that already exists
- A refusal is shown in the controller's words if the name is invalid or already exists

**Delete** (`Delete`): Moves the selected item to the project's trash.
- Asks for confirmation first: "Move to trash?"
- There is no permanent delete within the UI - items are moved to the unified Trash
- Getting items back is handled by the Trash (tsk-6446tp)
- Say "Move to trash", not "Delete for good"

**Context menu** (right click, menu key, long press): Open, New folder, Copy path, Move to trash.
- The menu takes extra entries from a list property so that the download card adds its own
- On desktop: popup menu beside the selection
- On phone: bottom sheet

**Refresh** (`F5`): Reloads the current folder listing.

| Web (`FilesApp.tsx`) | Native | Note |
|---|---|---|
| List with size and date | yes | plus sorting |
| Grid with picture thumbnails | no | Grid card |
| Live updates | yes | |
| New folder, delete, trash, rename | yes | Actions card |
| Upload, drag and drop | no | Upload card |
| Download, open picture | no | Download card |
| Read documents | yes | text and markdown; pictures not yet |
| Review state badges | no | Review card |

## Upload

Not built yet.

## Download

Not built yet.

## Grid

Not built yet.

## Reader

Opening a document (click, `Return`, or `--file <path>`) covers the page with the reader. `src/docengine.*` fetches,
checks and saves; `src/docstyle.*` parses and styles; `DocView.qml` and `DocOutline.qml` show it.

- Markdown (`md`, `markdown`, `mdown`): headings, lists, task lists, tables, code, quotes, links. A diagram block is
  shown as its source under "Diagram source". Text files (and files with no ending) are shown as written.
- **Outline:** beside the text in a wide window, a sheet on a phone or narrow window; the heading being read is marked.
- Text can be selected and copied. **Keys:** arrows, `Page Up`/`Page Down`, `Space`, `Home`, `End` scroll; `Escape` goes back.
- Over 2 MB, or not text: offered as a download into the Downloads folder (never overwrites).
- Pictures and other files are not opened yet.

**Untrusted content** (project files are written by agents): raw HTML is not read as HTML, every picture is replaced
by its words so nothing is loaded from anywhere, only `http` and `https` links open and only on a click, the fetched
copy gets a name of the app's own in a private temporary folder, and a download is named by the last part of the
file name with control characters and leading dots removed.

## Review

Not built yet.

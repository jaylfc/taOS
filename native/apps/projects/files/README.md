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
| Upload, drag and drop | yes | button, drop on the list or on a folder row (Upload section below) |
| Download, open picture | no | Download card |
| Read documents | yes | text and markdown; pictures not yet |
| Review state badges | no | Review card |

Tests: `tests/tst_projects_files.cpp` (`ctest -R apps_tst_projects_files`) against `tests/fake_files.py`.
`TAOS_FILES_SHOTS=<dir>` saves pictures.

## Actions

New folder, Move to trash and Copy path. `src/fileactions.*` is the engine (`FileActions` in Taos.Projects 1.0).
The page does not use it yet: there is no menu, dialog or key for these on the Files page.

- `files` is the page's `FilesEngine`. `busy` is true while a new folder or a move to the trash waits for its answer,
  and a second call while busy does nothing. `errorText` says why the last action did not happen; `clearError()` clears it.
- `nameProblem(name)` gives "" when a folder name can be used, else one sentence: the name is trimmed first; an empty
  name, `.`, `..`, a `/` or a zero character, more than 255 bytes, or a name already in the folder (capitals count).
  `newFolder(name)` sends nothing when the name has a problem and puts that sentence in `errorText`. The route answers
  "created" even for a folder that exists, so the check matters.
- `moveToTrash(entry)` takes a row of the engine and moves `entry.path` to the project's trash. An empty path sends nothing.
- A good answer turns `busy` off, clears `errorText`, refreshes the folder and sends `folderMade(name)` or `trashed(name)`.
  A refusal turns `busy` off and puts the reason in `errorText`, with no signal.
- When the folder or the project changes while a call runs, `busy` goes off and the late answer changes nothing.
  With no `files`, every call does nothing.
- `copyPath(entry)` puts `entry.path` on the clipboard.
- Routes: `POST /api/projects/{slug}/mkdir` with `{"path"}`, `DELETE /api/projects/{slug}/files/{path}`.

Tests: `tests/tst_projects_files_actions.cpp` (`ctest -R apps_tst_projects_files_actions`) against `tests/fake_files.py`.

## Upload

Files go into the folder shown with **Upload** at the end of the top bar (the system picker, several files at once),
or by dropping them on the list. Dropped on a folder's row they go into that folder; the list or the row is outlined
and a label says where they will go. A dropped folder is refused in plain words on the page's notice line.
`src/uploads.*` (the QML singleton `Uploads`) holds the queue; `UploadArea.qml` puts the button, the drop marks,
the bar and the question on the page; `TransferBar.qml` shows the rows.

- **One at a time, in order.** Each row says waiting, checking, sending, done, failed, cancelled or skipped, with a
  picture and words, never colour alone. **Cancel** is on every row that has not finished (on the running one it
  aborts the request), **Try again** on a failed or cancelled one, **Clear** takes the finished rows away. The bar
  shows only while there are rows. No percentage: the client reports none.
- **A name that is there already.** The route writes over a file of the same name without a word, so the folder is
  listed just before each file is sent. If the name is there, nothing is sent until the person picks **Replace**,
  **Keep both** (sent as the first free `name (2).ext`, `name (3).ext` ... after the names just listed) or **Skip**
  (`Escape`). A folder that cannot be listed sends nothing: the row fails and offers Try again.
- **The queue lives with the app.** Leaving the tab or the project does not stop it; signing out stops the running
  file and forgets every row. Without a connection a row fails; it never says done.
- **Keys:** `Tab` reaches Upload, the rows and their buttons; arrows move between rows; `Return` tries the
  current row again, `Delete` cancels it. In the question `Tab` moves between the buttons and `Escape` skips.
- **Phone:** Upload is a 44 px icon button, the bar spans the page above the totals line, the question is a bottom
  sheet with full width buttons.
- Routes: `GET /api/projects/{slug}/files?path=<folder>` (the check), then `POST /api/projects/{slug}/files/upload?path=<folder>`
  (multipart field `file`). The client stores a file under its own name, so Keep both sends a link with the free
  name, made in a private temporary folder.
- The picker is `QtQuick.Dialogs` `FileDialog`, the first use of that module in a native app. The installed runtime
  carries it: `install-desktop.sh` copies all of `qml/QtQuick` (Dialogs and its `quickimpl` included) and the
  libraries its plugins link to.

| Web (`FilesApp.tsx`) | Native | Note |
|---|---|---|
| Upload button, several files | yes | system picker |
| Drop files on the list | yes | plus drop on a folder row |
| Dropped folder | refused, said | the web drops only files too |
| "Uploading..." line | yes | one row per file with its state, Cancel and Try again |
| Same name | asks first | the web writes over without a word |
| Upload goes on after leaving | yes | stops on sign out |

Tests: `tests/tst_projects_files_upload.cpp` (`ctest -R apps_tst_projects_files_upload`) against `tests/fake_files.py`.
`TAOS_FILES_SHOTS=<dir>` saves pictures.

## Download

Not built yet.

## Grid

- **Grid view** with picture thumbnails for png, jpg, webp and gif under 10 MB; a glyph otherwise.
- **List/grid switch** remembered per project via the view mode setting.
- **Thumbnail loading**: only for visible tiles, two at a time, into a bounded cache that is emptied at sign-out.
- **Arrow keys** move in two directions (left/right/up/down); selection survives the switch between list and grid; `Enter` opens the file as in the list view.
- **Project trash is NOT in this card**: the unified Trash (tsk-6446tp) covers it for native and web.

| Web (`FilesApp.tsx`) | Native | Note |
|---|---|---|
| Grid with picture thumbnails | yes | Grid card |
| List with size and date | yes | plus sorting |
| Live updates | yes | |
| New folder, delete, trash, rename | no | Actions card |
| Upload, drag and drop | yes | button, drop on the list or on a folder row |
| Download, open picture | no | Download card |
| Read documents | yes | text and markdown; pictures not yet |
| Review state badges | no | Review card |

Tests: `tests/tst_projects_files_grid.cpp` (`ctest -R apps_tst_projects_files_grid`) against `tests/fake_files.py`.
`TAOS_FILES_SHOTS=<dir>` saves pictures.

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

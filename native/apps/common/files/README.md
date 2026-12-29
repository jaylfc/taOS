# The shared file parts

What taOS shows a place's files with: the list, the breadcrumb, the live folder, sorting and selection, upload and the
document reader. The Files tab of Projects uses them ([projects/files](../../projects/files/README.md)); a Files app
takes the same ones. `src/filesengine.*` holds the folder, the rows, the watch, sorting and selection;
`FileList.qml`, `FileRow.qml` and `Breadcrumb.qml` show them.

**A place** is what `Taos::Files` takes: `workspace`, `agent:<name>` or `project:<slug>`. The engines take it as
`location` (`FilesEngine`, `DocEngine`, `Uploads.add(location, folder, urls)`); an empty one asks nothing.
`FilesEngine.placeName` (default "this folder"; the Projects tab says "this project") is what the person reads for it:
"3 files in this folder", "Folder size unknown".

`src/filerows.*` makes a listing into rows and sorts them; it is safe to call off the GUI thread. A row also carries
`isLink` and `hidden` (a dot name).

**Another place.** A subclass of `FilesEngine` may replace how a folder is read, watched and counted (`load`, `list`,
`watch`, `unwatch`, `fetchStats`, `setState`) and hand in rows with `apply` or `adopt`; rows, order, selection,
breadcrumb and the dropping of late answers stay here. The Files app does this for this computer, Pictures and shared
folders ([files](../../files/README.md)).

**Using them.** In the app's or test's CMake, after `taos_apps_use_common`:

    taos_apps_use_file_parts(<target>)

and in QML `import Taos.FileParts 1.0`. `files.cmake` is included once by `native/apps/CMakeLists.txt`; it builds the
OBJECT library `taos_file_parts` and adds the QML at `qrc:/taos/qml/Taos/FileParts/`.

## Browse

- Folders first, then files: name, size, changed. The column headings sort (name A to Z, size and date largest and
  newest first; press again to turn round). The page's foot says how many files the whole place has and their size
  (`statsText`).
- The breadcrumb goes back up. The folder shown is watched: it updates by itself and keeps the selection and the
  place scrolled to. A folder that vanishes moves you to the nearest one left, and says so. Nothing is asked or
  watched while another tab shows.
- **Keys:** arrows, `Home`, `End`, `PageUp`, `PageDown` move; `Return` opens; `Backspace` or `Alt+Up` goes up.
- `--file <path>` (relative to the place's files) opens that file's folder, selects it and opens it (a folder is entered).
- Routes: `GET <root>/files`, `<root>/files/watch`, `<root>/stats`, where `<root>` is `Taos::Files::root(location)`:
  `/api/workspace`, `/api/agents/<name>/workspace` or `/api/projects/<slug>`.
- A file name is checked before use (one path segment, never `.` or `..`); the server's `path` field is not used.

**Parts** (`FileActions`, `UploadArea`, `FileGrid`, `FileOpener`, `DocView`): loaded by the page, used once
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

Tests: `tests/tst_file_parts.cpp` (`ctest -R apps_tst_file_parts`) for places, and the Files tab's
`apps_tst_projects_files*`, all against `projects/files/tests/fake_files.py`.

## Actions

New folder, Move to trash and Copy path. `src/fileactions.*` is the engine (`FileActions` in Taos.FileParts 1.0).
No page uses it yet: there is no menu, dialog or key for these.

- `files` is the page's `FilesEngine`. `busy` is true while a new folder or a move to the trash waits for its answer,
  and a second call while busy does nothing. `errorText` says why the last action did not happen; `clearError()` clears it.
- `nameProblem(name)` gives "" when a folder name can be used, else one sentence: the name is trimmed first; an empty
  name, `.`, `..`, a `/` or a zero character, more than 255 bytes, or a name already in the folder (capitals count).
  `newFolder(name)` sends nothing when the name has a problem and puts that sentence in `errorText`. The route answers
  "created" even for a folder that exists, so the check matters.
- `moveToTrash(entry)` takes a row of the engine and moves `entry.path` to the place's trash. An empty path sends nothing.
- A good answer turns `busy` off, clears `errorText`, refreshes the folder and sends `folderMade(name)` or `trashed(name)`.
  A refusal turns `busy` off and puts the reason in `errorText`, with no signal.
- When the folder or the place changes while a call runs, `busy` goes off and the late answer changes nothing.
  With no `files`, every call does nothing.
- `copyPath(entry)` puts `entry.path` on the clipboard.
- Routes: `POST <root>/mkdir` with `{"path"}`, `DELETE <root>/files/{path}`.

Tests: `projects/files/tests/tst_projects_files_actions.cpp` (`ctest -R apps_tst_projects_files_actions`).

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
- **The queue lives with the app.** Leaving the page or the place does not stop it; signing out stops the running
  file and forgets every row. Without a connection a row fails; it never says done.
- **Keys:** `Tab` reaches Upload, the rows and their buttons; arrows move between rows; `Return` tries the
  current row again, `Delete` cancels it. In the question `Tab` moves between the buttons and `Escape` skips.
- **Phone:** Upload is a 44 px icon button, the bar spans the page above the totals line, the question is a bottom
  sheet with full width buttons.
- Routes: `GET <root>/files?path=<folder>` (the check), then `POST <root>/files/upload?path=<folder>`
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

Tests: `projects/files/tests/tst_projects_files_upload.cpp` (`ctest -R apps_tst_projects_files_upload`).
`TAOS_FILES_SHOTS=<dir>` saves pictures.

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

**Untrusted content** (files may be written by agents): raw HTML is not read as HTML, every picture is replaced
by its words so nothing is loaded from anywhere, only `http` and `https` links open and only on a click, the fetched
copy gets a name of the app's own in a private temporary folder, and a download is named by the last part of the
file name with control characters and leading dots removed.

## Review

Not built yet.

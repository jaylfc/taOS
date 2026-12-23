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
- `--file <path>` (relative to the project's files) starts in that file's folder with it selected.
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
| Read documents | see Reader | |
| Review state badges | no | Review card |

Tests: `tests/tst_projects_files.cpp` (`ctest -R apps_tst_projects_files`) against `tests/fake_files.py`.
`TAOS_FILES_SHOTS=<dir>` saves pictures.

## Actions

Not built yet.

## Upload

Not built yet.

## Download

Not built yet.

## Grid

Not built yet.

## Reader

Not built yet.

## Review

Not built yet.

# A project's files

The files routes take the project **slug**, not its id.

## Browse

    taos-projects --project <id> --file reports/weekly.md

Opens the Files tab in that file's folder, selects the file and opens it (documents open in the reader). A second launch sends the flags to the running app.

    GET /api/projects/{slug}/files?path=<folder>        [{name, path, is_dir, size, modified}]
    GET /api/projects/{slug}/files/watch?path=<folder>  server-sent events: the complete listing on each change,
                                                        `event: error` when the folder is gone
    GET /api/projects/{slug}/stats                      {total_files, total_size}

An agent token needs the `files_read` grant on the project (`files_write` to change files). A token bound to
another project gets 404.

On screen, by accessibility tree: the list "Files in ..." with one item per row ("name, folder, changed ..." or
"name, file, size, changed ..."), the buttons "Go to <folder>", the headings "Sort by name / size / date" and the
status text with the project's file count.

## Actions

The following actions are available in the Files tab:

- **New folder** (`Ctrl+Shift+N`): Creates a new folder in the current project's files.
  - Validates the name: must not be empty, must not start with `/` or be `.` or `..`
  - Checks the listing for the name first, because the route answers OK for a folder that already exists
  - A refusal is shown in the controller's words if the name is invalid or already exists

- **Delete** (`Delete`): Moves the selected item to the project's trash.
  - Asks for confirmation first: "Move to trash?"
  - There is no permanent delete within the UI - items are moved to the unified Trash
  - Getting items back is handled by the Trash (tsk-6446tp)
  - Say "Move to trash", not "Delete for good"

- **Context menu** (right click, menu key, long press): Open, New folder, Copy path, Move to trash.
  - The menu takes extra entries from a list property so that the download card adds its own
  - On desktop: popup menu beside the selection
  - On phone: bottom sheet

- **Refresh** (`F5`): Reloads the current folder listing.

GET /api/projects/{slug}/mkdir          Create a new folder in the project's files.
DELETE /api/projects/{slug}/files/{path}  Move a file or directory to the project's trash.

An agent token needs the `files_write` grant on the project (`files_read` to view files). A token bound to
another project gets 404.

On screen, by accessibility tree: the list "Files in ..." with one item per row ("name, folder, changed ..." or
"name, file, size, changed ..."), the buttons "Go to <folder>", the headings "Sort by name / size / date" and the
status text with the project's file count.

- **Keys**: Delete asks, Ctrl+Shift+N new folder, F5 refresh.

## Upload

Not in the native app yet. An agent uploads with `POST /api/projects/{slug}/files/upload?path=<folder>`, multipart
field `file` (`files_write`).

## Download

No download button in the folder view yet. An agent reads a file with `GET /api/projects/{slug}/files/{path}`
(`files_read`).

## Grid

Not in the native app yet.

## Reader

    taos-projects --project <id> --file reports/weekly.md

Markdown and text files up to 2 MB open in the reader. Write reports as markdown with headings: they become the
outline. Pictures in a document are not shown (their description is), diagrams are shown as source, raw HTML is not
rendered, and only `http`/`https` links open. On screen: the document (role Document, named after the file), the
buttons "Back to the files" and "Outline", and the list "On this page".

## Review

Not in the native app yet.

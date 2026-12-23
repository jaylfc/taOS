# A project's files

The files routes take the project **slug**, not its id.

## Browse

    taos-projects --project <id> --file reports/weekly.md

Opens the Files tab in that file's folder with the file selected. A second launch sends the flags to the running app.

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

Not in the native app yet.

## Upload

Not in the native app yet. An agent uploads with `POST /api/projects/{slug}/files/upload?path=<folder>`, multipart
field `file` (`files_write`).

## Download

No download button in the folder view yet. An agent reads a file with `GET /api/projects/{slug}/files/{path}`
(`files_read`).

## Grid

Not in the native app yet.

## Reader

Not in the native app yet.

## Review

Not in the native app yet.

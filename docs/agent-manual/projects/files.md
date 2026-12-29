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

The native app has the engine for New folder and Move to trash (`native/apps/common/files/src/fileactions.*`), but the page does not use it yet:
there is no menu or key for it on screen.

    POST /api/projects/{slug}/mkdir                 {"path": "<folder>/<name>"}   -> {path, status: "created"}
    DELETE /api/projects/{slug}/files/{path}                                      -> {path, status: "deleted"}

Both need the `files_write` grant on the project. mkdir answers "created" also for a folder that already exists, so
list the folder first if that matters. Delete moves the file or folder to the project's trash, it does not erase it.

## Upload

    POST /api/projects/{slug}/files/upload?path=<folder>    multipart field `file`, optional form field `filename`
                                                            -> {name, path, stored_as, size, status}

Needs the `files_write` grant on the project; a token for another project gets 404. The route writes over a file of
the same name without asking: list the folder first (`GET /api/projects/{slug}/files?path=<folder>`) and send another
`filename` if the name is taken. `path` is the folder, never the file name.

There is no launch flag for uploading. On screen, by accessibility tree: the button "Upload files to <folder>", the
group "Uploads" with the list "Files being uploaded" (one item per file: "name, state and where"), the buttons
"Cancel <name>", "Try <name> again" and "Clear finished uploads", and the dialog "<name> is already in <folder>" with
"Keep both", "Replace the file in the folder" and "Skip this file". Files a person uploads show up in the folder's
watch like any other change.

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

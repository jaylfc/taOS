### Added
- Files can be put into a project from the native Projects app. In the Files tab, Upload (at the end of the top bar)
  opens the system picker for one or more files, and files dropped on the list go into the folder shown, or into a
  folder when dropped on its row. A dropped folder is refused with a plain sentence saying why.
- Uploads go one at a time, in order. A bar lists each file with its state (waiting, checking, sending, done, failed,
  cancelled or skipped), Cancel on the rows still to finish, Try again on failed or cancelled ones, and Clear for the
  finished ones. There is no percentage because the client reports none.
- Before each file is sent its folder is checked: when the name is already there, nothing is sent until you choose
  Replace, Keep both (saved as the first free "name (2)" style name) or Skip. A folder that cannot be checked sends
  nothing and the row offers Try again, so nothing is written over by surprise.
- Leaving the Files tab or the project does not stop the uploads; signing out stops them and clears the list.
- Keys: Tab reaches Upload, the rows and their buttons, the arrows move between rows, Return tries a row again,
  Delete cancels it, and Escape skips a file when asked about its name.
- On a phone Upload is an icon button, the bar spans the page and the question is a bottom sheet with large buttons.
- Agents upload with `POST /api/projects/{slug}/files/upload?path=<folder>` (multipart field `file`, `files_write`);
  the route writes over a file of the same name, so an agent lists the folder first.
- Known limits: no progress while a file is sent, folders cannot be uploaded (only the files in them), and the
  question about a name that is taken shows on the Files tab, so that file and the ones after it wait until it is
  answered there.

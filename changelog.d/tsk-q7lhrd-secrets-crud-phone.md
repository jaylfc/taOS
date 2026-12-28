### Fixed

- **Secrets app now persists add, edit, and delete to the server (`tsk-q7lhrd`).** Adding, editing, and deleting secrets in the web Secrets app now call `POST /api/secrets`, `PUT /api/secrets/{name}`, and `DELETE /api/secrets/{name}` with credentials and CSRF headers, update the list only after server confirmation, keep the dialog open with an inline alert on error, and render a stacked card layout on phone screens.

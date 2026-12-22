### Added

- Coding sessions collector: `python -m tinyagentos.session_collector` reports
  the coding tools running in tuiui on a machine to your controller, so a
  paired device can list them. It needs a collector credential you create and
  approve, and a tuiui with `ps --watch --json`. It only watches, and sends no
  titles, commands, arguments, paths or questions. See "Running the collector"
  in `docs/coding-sessions-live.md`.
- Known limits: not installed or started by taOS yet, and it watches only the
  default tuiui instance unless you add others with `--instance`.
- `--controller-file PATH` follows a controller whose address changes, with the same credential.
- A line from tuiui that cannot be read, or a tuiui that goes away, does not
  stop the collector; rows it can no longer vouch for show as `unknown`. Only
  known states are sent, and a user name is never sent as the project. After
  10 minutes without a usable list those rows are removed.
- A controller with its own certificate is used over https by pinning its
  fingerprint (line 2 of the credential file, the TLS port on line 3, both
  given by the controller when the credential is made). The
  credential is sent only to a server that shows that certificate, and
  redirects are not followed. `--controller-file` needs the fingerprint.
- `--allow-http` covers only a controller on the same machine.
- A bad or missing address file keeps the last good address and logs one line.
- Upgrade: none. To remove the collector, stop it, revoke its credential and
  delete the credential file.

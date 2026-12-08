### Security

- First-run setup now refuses cross-site requests on both its JSON and form paths. Setup through a front proxy that rewrites the Host header works once the public host is listed in `server.trusted_forwarded_hosts` (or `TAOS_TRUSTED_FORWARDED_HOSTS`); forwarded host headers are not trusted otherwise.

### Fixed

- The one-time cleanup of sessions with no user id retries on the next start when the session store could not be read, instead of marking itself done.
- A shell shortcut ticket opened by another signed-in person is refused without using it up, so its owner can still open it.

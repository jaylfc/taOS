### Fixed

- `taosctl cluster` worker-removal verbs (remove, revoke, block, unblock, drain, cancel-drain) now print to stderr instead of stdout and exit non-zero when the server refuses the call with 403, since those routes require a signed-in admin person in the taOS desktop rather than a bearer token.

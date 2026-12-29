# taos-client-ffi

The C ABI over `taos-client`, linked into `libtaosqt`. The contract, the list of operations and the error object are in
[include/taos_client.h](include/taos_client.h); Qt code uses the wrappers in `native/qt/taosqt/api.h`.

## File bytes

| Op | Arguments | Answer |
|---|---|---|
| `files.upload` | `location`, `dir`, `path` (absolute local file) | `{name, path, size, status, stored_as}` |
| `files.download` | `location`, `path`, `dest`, `overwrite` | `{bytes, content_type, dest}` |
| `http.download` | `path` (starts with `/api/`), `dest`, `overwrite` | `{bytes, content_type, dest}` |

- `location` is `workspace`, `agent:<name>`, `project:<slug>` or a shared folder name.
- A download writes a temporary file (`.taos-part-*`) beside `dest` and renames it into place. An existing `dest` is
  refused (`conflict`) before anything is asked, unless `overwrite` is true. A broken or cancelled transfer removes
  only its own temporary file.
- Local file trouble (missing, no permission, disk full) is `io`, not `network`.
- `http.download` refuses full URLs, other hosts and `..`, and redirects are not followed, so the session never leaves
  the controller.
- No progress is reported: a call has one answer. A transfer has no overall time limit; cancel the reply to stop it.
- A stream on a path ending in `/files/watch` has no idle timeout and no resume, because an unchanged folder is silent.
  An `event: error` frame (the folder is gone) arrives as a stream event named `error`; close the stream then, or it
  reconnects and hears it again.

Qt: `Taos::Files` wraps these and the list, mkdir, trash, stats, trash list and restore routes. It has no purge.

Tests: `cargo test --locked --manifest-path native/Cargo.toml -p taos-client -p taos-client-ffi`.

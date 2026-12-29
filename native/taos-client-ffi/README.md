# taos-client-ffi

The C ABI over `taos-client`, linked into `libtaosqt`. The contract, the list of operations and the error object are in
[include/taos_client.h](include/taos_client.h); Qt code uses the wrappers in `native/qt/taosqt/api.h`.

## Providers and keys

| Op | Arguments | Answer |
|---|---|---|
| `providers.types` / `.list` | none | `{all, cloud, local}` / `[provider]` |
| `providers.test` | `type`, `url` | `{reachable, response_ms, models, error}` |
| `providers.add` | `name`, `type`, `url?`, `api_key_secret?` | `{status, name, models_source?}` |
| `providers.patch` | `name`, `patch` (`enabled?`, `auto_manage?`, `keep_alive_minutes?`, `url?`, `api_key_secret?`) | `null` |
| `providers.remove` / `.start` / `.stop` | `name` (and `force?` for stop) | `null` |
| `secrets.create` / `.replace` | `name`, `value` (and `description?` for create) | `null` |
| `secrets.delete` | `name` | `null` |

- Everything but `providers.types` and `providers.list` is admin only.
- `value` is a key. No op reads one back, and a refusal of `secrets.create` or `.replace` carries only the status.
- `api_key_secret` is the secret's name. A field the controller did not send is `null`.

Qt: `Taos::Providers` and `Taos::Secrets`.

## Calendar

| Op | Arguments | Answer |
|---|---|---|
| `calendar.calendars` / `.create_calendar` | none / `body` | `[calendar]` / calendar |
| `calendar.events` | `start`, `end` (ISO with offset, end exclusive) | `[event]`, repeats as occurrences |
| `calendar.event` | `id` | the record |
| `calendar.create_event` / `.update_event` / `.move_event` | `body` / `id`, `body` | event |
| `calendar.delete_event` | `id`, `occurrence?`, `version?` | event (the series when one occurrence) |
| `calendar.restore_event` | `id`, `occurrence?` | event |

Writes put `version` in the body; a stale one answers 409 (`conflict`). Qt: `Taos::Calendar`.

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

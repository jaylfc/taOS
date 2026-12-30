### Fixed
- Failed mount no longer leaves a running container: mount specs are now validated before `incus launch`; if attachment fails after launch, the launched container is deleted and the error is returned (if delete fails, that is included in the error text).
- Second id mapping fix: `shift=true` is now only added to the incus disk device when the mount spec itself requests it, not whenever `host_uid` is set — this prevents a second id mapping when `raw.idmap` is already set separately in `create_container`.
- Path validation in `normalise_mount`: host and container paths are now refused with `ValueError` when they are empty, not absolute, contain `..` components, or contain newline, NUL, or colon characters. In `native.py`, spaces and `%` are also refused/quoted for systemd compatibility.
- Remote create with readonly mounts from app manifest now returns an error before launch, preventing the app from running without its data.
- Gitea service: added blank line before `[Install]` in the systemd unit template that was removed by accident.

### Fixed

- On the phone, a hangup of the KWin session (the terminal is lost or the session is interrupted) now ends as a failure instead of a clean exit, so systemd brings the previous shell back. A deliberate stop, such as `systemctl stop`, still ends the session cleanly.

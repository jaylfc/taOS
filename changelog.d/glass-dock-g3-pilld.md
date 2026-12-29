### Added

- **Shell: `taos-pilld` session daemon (Glass dock G3)** -- added the headless `my.taos.Pilld` D-Bus service owning the single ordered list of pill items (`code > volume/brightness > question, notification or timer end, the newest first > media > privacy > timer`), fail-closed lock screen filtering via `LockWatch`, local 2-minute one-shot login code extraction, untrusted media art URL sanitization, and direct forwarding to `notifyd` for question answers.

# taos-pilld

Headless session D-Bus daemon (`my.taos.Pilld`, `/my/taos/Pilld`, `my.taos.Pilld1`) owning the single ordered list of pill items shared by the dock, lock screen, web and phone faces.

## Priority order
`question > code > volume / brightness (1.5 s) > timer end > notification > media > privacy > timer`

## Security and privacy rules
- **Lock screen gate**: Fails closed via `Taos::Pairing::LockWatch` (`org.freedesktop.ScreenSaver`). While locked, only `volume` and `media` playback state (`playing`, `canControl`) are exposed; no names, titles, artists, art URLs, codes, or questions are returned, and `ConsumeCode` returns empty.
- **Login codes**: Extracted locally from notifications only when OTP context words are present, never logged, never broadcast in `GetItems`/`ItemsChanged` JSON, never sent to the clipboard, and removed after 2 minutes or on first `ConsumeCode`.
- **Single notification answer path**: `InvokeAction`, `Reply`, and notification `Dismiss` forward directly to `notifyd` (`my.taos.Notifyd.Presenter1`), so answering a question on any device removes it from the pill everywhere.
- **Untrusted media art**: Only local `file:` URLs and `data:image/...` URIs up to 4 MB are accepted; `http:` and `https:` URLs are rejected and never fetched.

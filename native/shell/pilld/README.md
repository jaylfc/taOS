# taos-pilld

Headless session D-Bus daemon (`my.taos.Pilld`, `/my/taos/Pilld`, `my.taos.Pilld1`) owning the single ordered list of pill items shared by the dock, lock screen, web and phone faces.

## Priority order
`question > code > volume / brightness (1.5 s) > timer end > notification > media > privacy > timer`

## Security and privacy rules
- **Lock screen gate**: Fails closed via `Taos::Pairing::LockWatch` (`org.freedesktop.ScreenSaver`). While locked, only `volume` and `media` playback state (`playing`, `canControl`) are exposed; no names, titles, artists, art URLs, codes, or questions are returned, and `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are refused.
- **Registered faces and caller checks**: Faces register via `RegisterFace()` and must resolve via `/proc/<pid>/exe` inside `/opt/taos/shell/bin`. `ItemsChanged` and `LockedChanged` are sent as targeted D-Bus signals only to registered faces (never broadcast); `GetItems`, `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are accepted only from registered faces. `PushNotification` and `CloseNotification` are accepted only from the owner of `org.freedesktop.Notifications`.
- **Login codes**: Extracted locally from notifications only when a strong OTP phrase is adjacent to the number, never logged, masked in the companion notification item, never sent to the clipboard, and removed after 2 minutes, on replacement, or on first `ConsumeCode`.
- **Single notification answer path**: `InvokeAction`, `Reply`, and notification `Dismiss` forward directly to `notifyd` (`my.taos.Notifyd.Presenter1`), which authorizes `taos-pilld` alongside `taos-toasts`; `taos-pilld` keeps an item if `notifyd` refuses the call.
- **Untrusted media art**: Only local `file:` URLs up to 4 MB and inline `data:image/...` URIs up to 64 KB are accepted; `http:` and `https:` URLs are rejected and never fetched.

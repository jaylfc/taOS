# taos-pilld

Headless session D-Bus daemon (`my.taos.Pilld`, `/my/taos/Pilld`, `my.taos.Pilld1`) owning the single ordered list of pill items shared by the dock, lock screen, web and phone faces.

## Priority order
`question > code > volume / brightness (1.5 s) > timer end > notification > media > privacy > timer`

## Security and privacy rules
- **Lock screen gate**: Fails closed via `Taos::Pairing::LockWatch` (`org.freedesktop.ScreenSaver`). While locked, only `volume` and `media` playback state (`playing`, `canControl`) are exposed; no names, titles, artists, art URLs, codes, or questions are returned, and `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are refused.
- **Registered faces and caller checks**: Faces register via `RegisterFace()` and must match both the path and `(st_dev, st_ino)` of `/proc/<pid>/exe` inside `/opt/taos/shell/bin`. `ItemsChanged` and `LockedChanged` are sent as targeted D-Bus signals only to registered faces (never broadcast); `GetItems`, `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are accepted only from registered faces. After a restart of `taos-pilld`, faces must call `RegisterFace()` again. `PushPrivacy` requires a verified taOS shell caller (checked once per unique bus name and forgotten on disconnect), and tracks a set of active senders per kind so only the sender(s) that set an indicator may clear it. `PushNotification` and `CloseNotification` are accepted only from the owner of `org.freedesktop.Notifications`, and `taos-notifyd` verifies `my.taos.Pilld` once when it appears, remembers its unique bus name, and sends notifications only to that unique name. This check keeps out sandboxed and unknown programs; it is not a wall against a program that already runs with all rights of the same account (such a program could load itself into one of ours).
- **Login codes**: Extracted locally from notifications only when a strong OTP phrase is adjacent to the number, never logged, masked in the companion notification item, never sent to the clipboard, and removed after 2 minutes, on replacement, or on first `ConsumeCode`.
- **Single notification answer path**: `InvokeAction`, `Reply`, and notification `Dismiss` forward directly to `notifyd` (`my.taos.Notifyd.Presenter1`), which authorizes `taos-pilld` alongside `taos-toasts`; `taos-pilld` keeps an item if `notifyd` refuses the call.
- **Untrusted media art**: Only local `file:` URLs up to 4 MB and inline `data:image/...` URIs up to 64 KB are accepted; `http:` and `https:` URLs are rejected and never fetched.

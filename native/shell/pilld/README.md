# taos-pilld

Headless session D-Bus daemon (`my.taos.Pilld`, `/my/taos/Pilld`, `my.taos.Pilld1`) owning the single ordered list of pill items shared by the dock, lock screen, web and phone faces.

## Priority order
`question > code > volume / brightness (1.5 s) > timer end > notification > media > privacy > timer`

## Security and privacy rules
- **Lock screen gate**: Fails closed via `Taos::Pairing::LockWatch` (`org.freedesktop.ScreenSaver`). While locked, only `volume` and `media` playback state (`playing`, `canControl`) are exposed; no names, titles, artists, art URLs, codes, or questions are returned, and `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are refused.
- **Registered faces and caller checks**: Faces register via `RegisterFace()` and must match both the path and `(st_dev, st_ino)` of `/proc/<pid>/exe` inside `/opt/taos/shell/bin`. `ItemsChanged` and `LockedChanged` are sent as targeted D-Bus signals only to registered faces (never broadcast); `GetItems`, `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are accepted only from registered faces. After a restart of `taos-pilld`, faces must call `RegisterFace()` again. `PushPrivacy` requires a verified taOS shell caller (checked once per unique bus name and forgotten on disconnect), and tracks a set of active senders per kind so only the sender(s) that set an indicator may clear it. `PushNotification` and `CloseNotification` are accepted only from the owner of `org.freedesktop.Notifications`, and `taos-notifyd` verifies `my.taos.Pilld` once when it appears, remembers its unique bus name, and sends notifications only to that unique name. This check keeps out sandboxed and unknown programs; it is not a wall against a program that already runs with all rights of the same account (such a program could load itself into one of ours).
- **Login codes**: Extracted locally from notifications only when a strong OTP phrase is adjacent to the number, never logged, masked in the companion notification item, never sent to the clipboard, and removed after 2 minutes, on replacement, or on first `ConsumeCode`.
- **Single notification answer path**: `InvokeAction`, `Reply`, and notification `Dismiss` forward directly to `notifyd` (`my.taos.Notifyd.Presenter1`), which authorizes `taos-pilld` alongside `taos-toasts`; `taos-pilld` keeps an item if `notifyd` refuses the call.
- **Do Not Disturb and muted apps**: `taos-pilld` follows `~/.config/taos/notifications.json` (`ToastSettings`) live and applies `decide()` from `toasts/src/toast.cpp` to every incoming notification and replacement: muted apps are always dropped (including critical notifications and login codes), Do Not Disturb holds back non-critical notifications while allowing critical ones through, and replacing a shown notification after muting removes the old item (matching `taos-toasts`, where already-shown items finish naturally). Volume, brightness, media, privacy and timers are untouched.
- **Untrusted media art**: Only local `file:` URLs up to 4 MB and inline `data:image/...` URIs up to 64 KB are accepted; `http:` and `https:` URLs are rejected and never fetched.

## Music (MPRIS)

`taos-pilld` follows every `org.mpris.MediaPlayer2.*` player on the session bus, also ones that start later, and
drops a player's item when its name goes. A playing player is shown before a paused one, then the newest change
(track or play state). Stopped players are not shown. All calls to players are asynchronous and position is never
polled: it is read on a change, on `Seeked` and when a face opens the card, and the face counts on from there.

Media items carry `title`, `artist`, `appName`, `icon` (the player's desktop id), `artUrl`, `playing`,
`canControl`, `canPlayPause`, `canNext`, `canPrevious`, `canSeek`, `positionMs`, `positionAtMs`, `lengthMs`.
While locked only `playing`, `canControl`, `canPlayPause`, `canNext` and `canPrevious` remain, with an opaque id.

Cover art: only `file:` (up to 4 MB) and `data:image` are shown; an `http(s)` cover is not fetched and the
player's icon (or a note) is shown. By their sources on 28 December 2026: Chromium writes a temporary file and
gives `file://`; VLC (3.0.x) passes its item's art address through: `file://` from its art cache, the feed's `http` address
for a podcast (`modules/demux/playlist/podcast.c`), or `attachment://` for art inside a file; Sidra gives Apple's `https` address first and replaces it with `file://` once downloaded.

## Timer

One timer, owned by `taos-pilld`, kept in `$XDG_STATE_HOME/taos/pill-timer.json` (mode 0600) as a wall-clock
deadline, so it survives a restart and suspend (checked at least every 30 s). Its end shows in the pill and is
sent as one notification; dismissing it closes that notification.

## Controls

For registered faces only (same caller check as reading items): `MediaControl(id, "playpause"|"next"|"previous")`,
`MediaSeek(id, ms)`, `RefreshMedia(id)`, `StartTimer(seconds, "timer"|"focus")`, `PauseTimer`, `ResumeTimer`,
`CancelTimer`, `IsLocked`. The player is looked up from pilld's own list and its capability checked again. While
locked, play, pause and skip work; seeking and the timer do not. There is no separate command line for these:
agents use the pill's accessibility actions (players are also reachable directly over MPRIS).

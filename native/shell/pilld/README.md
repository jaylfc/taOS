# taos-pilld

Headless session D-Bus daemon (`my.taos.Pilld`, `/my/taos/Pilld`, `my.taos.Pilld1`) owning the single ordered list of pill items shared by the dock, lock screen, web and phone faces.

## Priority order
`code > volume / brightness (1.5 s) > question, notification, timer end (the newest) > media > privacy > timer`

A question stays until it is closed, so what lasts only seconds (volume, brightness) or two minutes at most (a login
code) is shown over it. A question, a message and a finished timer share one place and the newest is on top: a message
that comes while a question waits is seen for its normal time, then the question comes back. Media, the privacy item
and a running timer stay behind a question, and the music and timer card does not open.

## Security and privacy rules
- **Lock screen gate**: Fails closed via `Taos::Pairing::LockWatch` (`org.freedesktop.ScreenSaver`). While locked, only `volume` and `media` playback state (`playing`, `canControl`) are exposed; no names, titles, artists, art URLs, codes, or questions are returned, and `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are refused (`PeekCode` returns nothing).
- **Registered faces and caller checks**: Faces register via `RegisterFace()` and must match both the path and `(st_dev, st_ino)` of `/proc/<pid>/exe` inside `/opt/taos/shell/bin`. `ItemsChanged` and `LockedChanged` are sent as targeted D-Bus signals only to registered faces (never broadcast); `GetItems`, `PeekCode`, `ConsumeCode`, `Dismiss`, `InvokeAction` and `Reply` are accepted only from registered faces. After a restart of `taos-pilld`, faces must call `RegisterFace()` again. `PushPrivacy` requires a verified taOS shell caller (checked once per unique bus name and forgotten on disconnect), and tracks a set of active senders per kind so only the sender(s) that set an indicator may clear it. `PushNotification`, `ExpireNotification` and `CloseNotification` are accepted only from the owner of `org.freedesktop.Notifications`, and `taos-notifyd` verifies `my.taos.Pilld` once when it appears, remembers its unique bus name, and sends notifications only to that unique name. This check keeps out sandboxed and unknown programs; it is not a wall against a program that already runs with all rights of the same account (such a program could load itself into one of ours).
- **Login codes**: Extracted locally from notifications only when a strong OTP phrase is adjacent to the number, never logged, masked in the companion notification item, put on the clipboard only when the person presses Copy (see "Login code"), and removed after 2 minutes, on replacement, or on first `ConsumeCode`.
- **Single notification answer path**: `InvokeAction`, `Reply`, and notification `Dismiss` forward directly to `notifyd` (`my.taos.Notifyd.Presenter1`), which authorizes `taos-pilld` alongside `taos-toasts`; `taos-pilld` keeps an item if `notifyd` refuses the call.
- **Do Not Disturb and muted apps**: `taos-pilld` follows `~/.config/taos/notifications.json` (`ToastSettings`) live and applies `decide()` from `toasts/src/toast.cpp` to every incoming notification and replacement: muted apps are always dropped (including critical notifications and login codes), Do Not Disturb holds back non-critical notifications while allowing critical ones through, and replacing a shown notification after muting removes the old item (matching `taos-toasts`, where already-shown items finish naturally). Volume, brightness, media, privacy and timers are untouched.
- **Untrusted media art**: Only local `file:` URLs up to 4 MB and inline `data:image/...` URIs up to 64 KB are accepted; `http:` and `https:` URLs are rejected and never fetched.

## Music (MPRIS)

`taos-pilld` follows every `org.mpris.MediaPlayer2.*` player on the session bus, also ones that start later, and
drops a player's item when its name goes. A playing player is shown before a paused one, then the newest change
(track or play state). Stopped players are not shown. All calls to players are asynchronous and position is never
polled: it is read on a change, on `Seeked` and when a face opens the card, and the face counts on from there.

Media items carry `title`, `artist`, `appName`, `icon` (the player's desktop id), `artUrl`, `playing`,
`canControl`, `canPlayPause`, `canNext`, `canPrevious`, `canSeek`, `positionMs`, `positionAtMs`, `lengthMs` and
`track` (a number that changes with the track).
While locked only `playing`, `canControl`, `canPlayPause`, `canNext` and `canPrevious` remain, with an opaque id.

Cover art: only `file:` (up to 4 MB) and `data:image` are shown; an `http(s)` cover is not fetched and the
player's icon (or a note) is shown. By their sources on 28 December 2026: Chromium writes a temporary file and
gives `file://`; VLC (3.0.x) passes its item's art address through: `file://` from its art cache, the feed's `http` address
for a podcast (`modules/demux/playlist/podcast.c`), or `attachment://` for art inside a file; Sidra gives Apple's `https` address first and replaces it with `file://` once downloaded.

## Timer

One timer, owned by `taos-pilld`, kept in `$XDG_STATE_HOME/taos/pill-timer.json` (mode 0600) as a wall-clock
deadline, so it survives a restart and suspend (checked at least every 30 s). Its end shows in the pill and is
sent as one notification; dismissing it closes that notification.

## Login code

A face copies with `PeekCode(id)` (registered faces only, nothing while locked), puts the code on the clipboard
marked `x-kde-passwordManagerHint=secret`, and calls `ConsumeCode(id)` only if the clipboard is still its own a
quarter of a second later. Otherwise the code stays and the pill says "Could not copy". KWin cancels a selection
it refuses, which is what that check sees (read in KWin 6.3's source, not yet seen on a running desktop).

A code outlives its pop-up: when the pop-up's time runs out, `taos-notifyd` calls `ExpireNotification(id)`, which
drops the message and keeps the code until it is copied or its 2 minutes are over. `ConsumeCode(id)` takes the code's own
message off the pill too. `CloseNotification(id)` (the person dismissed it, or the app took it back) drops both.

## Keyboard and closing the card

`Super+D`, then `Enter` on the pill, opens the card with the keyboard on its first button. `Left` and `Right` move
between the controls. The position bar is one stop (`Left` from the first button): there `Left` and `Right` move
ten seconds, `Home` goes to the start, `Enter` does nothing, `Tab` or `Down` moves on to the buttons, `Shift+Tab`
leaves the card for the island before, and `Escape` closes the card.
A card opened with the mouse holds the keyboard too (below), but of its keys only `Escape` does anything there:
it closes the card. Until then, or until a window is clicked, typing reaches no window.

A click on a window, the desktop or another island closes the card, and the click still does what it would have
done. There is no catcher over the screen: while the card is open the dock surface may hold the keyboard, and
losing it closes the card. Closed by its own arrow or `Escape`, the keyboard goes back to the window that had it.
A click on a surface that never takes the keyboard (the top bar, a toast, the volume display) leaves the card
open, and so does any click while `Super+D` holds the keyboard.

## Controls

For registered faces only (same caller check as reading items): `MediaControl(id, "playpause"|"next"|"previous")`,
`MediaSeek(id, ms, track)`, `RefreshMedia(id)`, `StartTimer(seconds, "timer"|"focus")`, `PauseTimer`, `ResumeTimer`,
`CancelTimer`, `IsLocked`. The player is looked up from pilld's own list and its capability checked again. While
locked, play, pause and skip work; seeking and the timer do not. A seek whose `track` is not the current one is
refused, so a click on a bar drawn for the last track does not move the new one. There is no separate command line for these:
agents use the pill's accessibility actions (players are also reachable directly over MPRIS).

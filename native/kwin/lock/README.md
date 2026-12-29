# native/kwin/lock: the taOS lock screen

The lock screen the KWin session uses, installed where kscreenlocker reads it:
`share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/LockScreen.qml`
under the taOS kwin prefix (the package borrows the Plasma shell name; see
`layout.tsv` and `manifest/host-listing.tsv`).

## The picture behind it

Both lock screens take the first of these that exists and loads, from `~/.local/state/taos/` (links kept by
`../wallpaper/taos-kwin-wallpaper`): `current-wallpaper-lock` (only while the person chose a lock screen picture of
their own), `current-wallpaper-own` (the theme's own file, under the strong scrim), `current-wallpaper` (the desktop
picture without the taOS name), then the shipped default.

## The Plasma 6 authenticator contract

kscreenlocker's greeter injects one context object, `authenticator`
(`PamAuthenticators` in kscreenlocker), and the lock screen drives PAM through
it. The Plasma 6 order (changed from Plasma 5's `tryUnlock()`; see the KDE
"Porting themes to Plasma 6" guide) is:

1. Do NOT start authentication at load. A PAM conversation opened while the
   screen loads goes stale after a long lock, and Enter then does nothing.
2. On Enter, keep the typed password (`pending`) and call
   `authenticator.startAuthenticating()` once.
3. When PAM asks for the secret (`promptForSecretChanged`, or `promptChanged`
   on stacks that surface it there), call `authenticator.respond(<password>)`.
4. `failed(kind)` clears the field and allows a retry; it must NOT restart PAM
   by itself.
5. `succeeded()` quits the greeter.
6. A watchdog (`watchdogInterval`, 20 s by default) gives the field back if PAM
   never answers, so the screen can never hang silently.

The event names matter: `onPrompt` became `onPromptChanged`, and
`onInfoMessage`/`onErrorMessage` became `onInfoMessageChanged`/
`onErrorMessageChanged` in Plasma 6.

## Test

`tst_lockscreen.qml` runs under qmltestrunner (Qt Quick Test): it loads the
real `LockScreen.qml` with a mock `authenticator` context object and pins the
contract above, including the RED discriminator (no `startAuthenticating()`
before Enter) and the watchdog reset. It is registered in the shell CTest suite
as `lockscreen-unlock-order` (`native/shell/CMakeLists.txt` includes this
directory), so `ctest -R lockscreen` runs it; CI's shell job runs the full
suite. Run it directly with:

    qmltestrunner -input tst_lockscreen.qml

with `QT_QPA_PLATFORM=offscreen`. The test needs no build step: it is plain QML.

## Hand-test

Lock the session with Meta+L, wait over a minute (so any PAM conversation
would go stale), then unlock: Enter must start authentication, the password
prompt must appear, and the correct password must unlock. A wrong password
must clear the field and allow an immediate retry.

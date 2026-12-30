// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QUrl>

#include "taosqt/app.h"

namespace Taos {

/// The whole `main()` of a QML app: QGuiApplication, App::configure, single
/// instance (a second launch raises the first window), a Session on the
/// controller (`TAOS_URL` or http://127.0.0.1:6969) whose TokenSource is the
/// shared desktop session (DesktopSessionTokenSource), the default Client, the
/// Taos QML module (types plus the `Taos` singleton) and the style module
/// `Taos.Style`; then loads `mainQml` and starts the Session. Generated into
/// every app by taos_add_native_app; apps do not write C++. Needs Qt Qml.
TAOSQT_EXPORT int runQmlApp(int argc, char *argv[], const AppInfo &info, const QUrl &mainQml);

/// Phone chrome: when the environment variable TAOS_PHONE_CHROME is exactly "1" (the phone sets it in
/// /etc/taos/shell.env), turn off the taOS title bar of `root` by setting its `titleBar` property to
/// false, and keep the window frameless (Qt::FramelessWindowHint), so the compositor draws no title bar
/// of its own either. On a phone the shell shows every app full screen with its own switcher, so the desktop
/// close/minimise/full-size buttons make no sense there. Unset or any other value changes nothing, and a
/// root without a `titleBar` property (an app that is not a TaosWindow) is left alone. Returns true when
/// it turned the title bar off. runQmlApp calls it after loading, before the first frame.
TAOSQT_EXPORT bool applyPhoneChrome(QObject *root);

/// Whether apps run as on the phone: TAOS_PHONE_CHROME is exactly "1" (unset or anything else is not a phone).
/// The one place that reads it; QML has it as `TaosStyle.phoneRoom(width)` through the `PhoneChrome` singleton.
TAOSQT_EXPORT bool phoneChrome();

/// Whether the desktop draws the frame of an app window: a Wayland window in the taOS KWin session. Everywhere else
/// (the phone, another session, no compositor) the app draws its own title bar, so no window is ever without buttons.
/// QML has it as the `WindowFrame` singleton: TaosWindow must know it BEFORE its window is made, because Qt asks the
/// compositor for a frame only then (later it draws a plain one of its own). TAOS_WINDOW_FRAME=desktop|app decides
/// by hand, for tests.
TAOSQT_EXPORT bool desktopDrawsFrame();
} // namespace Taos

// SPDX-License-Identifier: AGPL-3.0-or-later
// An app must never inherit the layer-shell integration of the shell component that launched it: with it the app's
// windows are layer surfaces (no minimise, nothing can stack above them). Apps drop it before building the application.
#include <QtTest>

#include "taosqt/app.h"

class TstShellEnv : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void inheritedLayerShellIsDropped()
    {
        qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
        Taos::App::dropInheritedShellIntegration();
        QVERIFY(!qEnvironmentVariableIsSet("QT_WAYLAND_SHELL_INTEGRATION"));
    }
    void absentStaysAbsent()
    {
        qunsetenv("QT_WAYLAND_SHELL_INTEGRATION");
        Taos::App::dropInheritedShellIntegration();
        QVERIFY(!qEnvironmentVariableIsSet("QT_WAYLAND_SHELL_INTEGRATION"));
    }
};

QTEST_GUILESS_MAIN(TstShellEnv)
#include "tst_shellenv.moc"

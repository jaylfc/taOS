// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Two offscreen outputs for a test: "desk" 1920x1080 (the primary) and "phone" 390x844.
#include <QCoreApplication>
#include <QFile>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <QTemporaryDir>
#include <qpa/qplatformnativeinterface.h>

#include "formfactor.h"

namespace twoscreens {

inline QJsonObject config(bool withDesk) {
    auto screen = [](const char *name, int x, int w, int h) {
        return QJsonObject{{"name", name}, {"x", x}, {"y", 0}, {"width", w}, {"height", h},
                           {"logicalDpi", 96}, {"logicalBaseDpi", 96}, {"dpr", 1}};
    };
    // Away from the origin on purpose: shell windows never set a position, and this platform would move one at
    // 0,0 to whatever screen lies there. On Wayland a window's screen is the output its surface is on.
    QJsonArray a;
    if (withDesk) a << screen("desk", 10000, 1920, 1080);
    a << screen("phone", 20000, 390, 844);
    return {{"synchronousWindowSystemEvents", true}, {"screens", a}};
}

// Call before the QGuiApplication; the folder must outlive it.
inline void usePlatform(const QTemporaryDir &dir) {
    QFile f(dir.filePath(QStringLiteral("screens.json")));
    if (f.open(QIODevice::WriteOnly)) f.write(QJsonDocument(config(true)).toJson());
    f.close();
    qputenv("QT_QPA_PLATFORM", "offscreen:configfile=" + f.fileName().toUtf8());
}

inline QScreen *named(const char *name) {
    for (QScreen *s : QGuiApplication::screens())
        if (s->name() == QLatin1String(name)) return s;
    return nullptr;
}

// Unplug the primary. The offscreen platform offers this to tests as a native function.
inline bool unplugDesk() {
    auto *ni = QGuiApplication::platformNativeInterface();
    auto fn = ni ? ni->nativeResourceForIntegration("setConfiguration") : nullptr;
    if (!fn) return false;
    reinterpret_cast<void (*)(const QJsonObject &, QPlatformNativeInterface *)>(fn)(config(false), ni);
    QCoreApplication::processEvents();
    return !named("desk");
}

// What the QML of this window reads as `FormFactor`.
inline FormFactor *of(const QQuickView *v) {
    if (!v || !v->rootObject()) return nullptr;
    return qobject_cast<FormFactor *>(qmlContext(v->rootObject())->contextProperty(QStringLiteral("FormFactor")).value<QObject *>());
}

}  // namespace twoscreens

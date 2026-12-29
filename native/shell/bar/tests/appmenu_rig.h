// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Test support for the app menu: a private bus with a fake window bridge on it.
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <memory>

#include "appmenu/appmenucontroller.h"
#include "fakebus.h"

inline QVariantMap win(const char *uuid, const char *app, qint64 pid, bool focused, const char *location = "host") {
    return {{"uuid", uuid}, {"app_id", app}, {"res_class", app}, {"pid", pid}, {"focused", focused},
            {"location", location}};
}

class Rig {
public:
    PrivateBus bus;
    QDBusConnection bridgeBus{QStringLiteral("none")};
    std::unique_ptr<FakeTree> bridge;
    std::unique_ptr<WindowTracker> tracker;
    std::unique_ptr<AppMenuController> menu;
    QByteArray state = "{\"windows\":[]}";
    QList<QStringList> verbs;
    bool locked = false;

    bool start() {
        if (!bus.start()) return false;
        bridgeBus = bus.connect(QStringLiteral("rig-bridge"));
        bridge = std::make_unique<FakeTree>(bridgeBus);
        bridge->methods["org.taos.KWinBridge.Get"] = [this](const QDBusMessage &m) {
            bridge->reply(m, {QString::fromUtf8(state)});
        };
        bridge->methods["org.taos.KWinBridge.Verb"] = [this](const QDBusMessage &m) {
            verbs.append({m.arguments().value(0).toString(), m.arguments().value(1).toString()});
            bridge->reply(m, {QStringLiteral("ok")});
        };
        if (!bridgeBus.registerService(QStringLiteral("org.taos.KWinBridge"))) return false;
        tracker = std::make_unique<WindowTracker>(bus.connect(QStringLiteral("rig-bar")));
        menu = std::make_unique<AppMenuController>(tracker.get());
        menu->setLockProbe([this] { return locked; });
        tracker->start();
        return true;
    }
    void show(const QList<QVariantMap> &windows) {
        QJsonArray a;
        for (const QVariantMap &w : windows) a.append(QJsonObject::fromVariantMap(w));
        state = QJsonDocument(QJsonObject{{"windows", a}}).toJson(QJsonDocument::Compact);
        bridge->emitSignal(QStringLiteral("/org/taos/KWinBridge"), QStringLiteral("org.taos.KWinBridge"),
                           QStringLiteral("Changed"), {});
    }
    ~Rig() {
        menu.reset();
        tracker.reset();
        bridge.reset();
        for (const char *n : {"rig-bridge", "rig-bar"}) QDBusConnection::disconnectFromBus(QLatin1String(n));
    }
};

// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Test support for the app menu: a private bus with a fake window bridge on it.
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTemporaryDir>
#include <memory>

#include "appmenu/appmenucontroller.h"
#include "fakebus.h"
#include "fakedbusmenu.h"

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
    std::unique_ptr<MenuRegistrar> registrar;
    std::unique_ptr<AppMenuController> menu;
    QTemporaryDir dir;
    QStringList connections;

    // An application with a menu bar, on a connection of its own, registered as its toolkit would.
    std::unique_ptr<FakeDBusMenuServer> app(const QStringList &titles, uint windowId = 7) {
        const QString name = QStringLiteral("rig-app-%1").arg(connections.size());
        connections << name;
        QDBusConnection c = bus.connect(name);
        auto server = std::make_unique<FakeDBusMenuServer>(c, c.baseService(), QStringLiteral("/MenuBar/1"));
        int id = 0;
        for (const QString &t : titles) {
            ++id;
            server->addItem(0, id * 100, {{"label", t}, {"children-display", "submenu"}});
            server->addItem(id * 100, id * 100 + 1, {{"label", t + " one"}});
        }
        QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("com.canonical.AppMenu.Registrar"),
            QStringLiteral("/com/canonical/AppMenu/Registrar"), QStringLiteral("com.canonical.AppMenu.Registrar"),
            QStringLiteral("RegisterWindow"));
        m.setArguments({windowId, QVariant::fromValue(QDBusObjectPath(QStringLiteral("/MenuBar/1")))});
        c.asyncCall(m);
        return server;
    }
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
        QDBusConnection bar = bus.connect(QStringLiteral("rig-bar"));
        registrar = std::make_unique<MenuRegistrar>(bar, dir.filePath(QStringLiteral("menus.json")));
        registrar->start();
        registrar->setActive(true);
        registrar->setForeign(true);  // the tests' programs register as other programs do
        menu = std::make_unique<AppMenuController>(tracker.get(), registrar.get(), bar);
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
        registrar.reset();
        tracker.reset();
        bridge.reset();
        for (const QString &n : std::as_const(connections)) QDBusConnection::disconnectFromBus(n);
        for (const char *n : {"rig-bridge", "rig-bar"}) QDBusConnection::disconnectFromBus(QLatin1String(n));
    }
};

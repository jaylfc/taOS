// SPDX-License-Identifier: AGPL-3.0-or-later
// The drawn dock with its agents island and panel: the Agents app's fake controller, a fake taos-window and lock
// screen. What test_dockagents.cpp stands on.
#pragma once

#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QQmlEngine>
#include <QQmlPropertyMap>
#include <QQuickItem>
#include <QQuickView>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>
#include <memory>

#include "agentspanel.h"
#include "dockcontroller.h"
#include "dockmanager.h"
#include "dockmetrics.h"
#include "fakebus.h"
#include "fakescreensaver.h"
#include "iconprovider.h"
#include "limitspanel.h"
#include "taosqt/desktopsession.h"
#include "theme.h"
#include "thememanager.h"

struct FakeController {
    QProcess proc;
    quint16 port = 0;
    bool start() {
        proc.start(QStringLiteral("python3"), {QStringLiteral(FAKE_AGENTS_PY)});
        if (!proc.waitForReadyRead(10000)) return false;
        const QByteArray line = proc.readLine();
        if (line.startsWith("LISTENING ")) port = line.mid(10).trimmed().toUShort();
        return port != 0;
    }
    ~FakeController() { proc.kill(); proc.waitForFinished(3000); }   // only the process this object started
    QString url() const { return QStringLiteral("http://127.0.0.1:%1").arg(port); }
    QByteArray request(const char *method, const char *path, const QByteArray &body = {}) {
        QTcpSocket s;
        s.connectToHost(QStringLiteral("127.0.0.1"), port);
        if (!s.waitForConnected(3000)) return {};
        s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
                + QByteArray::number(body.size()) + "\r\n\r\n" + body);
        s.waitForBytesWritten(3000);
        QByteArray all;
        while (s.state() == QAbstractSocket::ConnectedState && s.waitForReadyRead(3000)) all += s.readAll();
        all += s.readAll();
        return all.mid(all.indexOf("\r\n\r\n") + 4);
    }
    void config(const QJsonObject &o) { request("POST", "/__fake/config", QJsonDocument(o).toJson(QJsonDocument::Compact)); }
    // The lifecycle requests received, by path.
    QStringList posts() {
        QStringList out;
        for (const QJsonValue &v : QJsonDocument::fromJson(request("GET", "/__fake/calls")).array()) out << v.toObject().value(QStringLiteral("path")).toString();
        return out;
    }
    int requests() { return QJsonDocument::fromJson(request("GET", "/__fake/stats")).object().value(QStringLiteral("requests")).toInt(); }
};

struct AgentsRig {
    QTemporaryDir tmp;
    PrivateBus bus;
    FakeController fake;
    std::unique_ptr<FakeScreenSaver> saver;
    QDBusConnection service = QDBusConnection(QString());
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DockController *dock = nullptr;
    DockMetrics *metrics = nullptr;
    AgentsPanel *panel = nullptr;
    LimitsPanel *limits = nullptr;
    DockManager *manager = nullptr;
    QQmlEngine *engine = nullptr;
    QStringList spawned;
    QObject parts;

    static QJsonObject usualMoods() {
        return {{"researcher", "working"}, {"courier", "needs_you"}, {"scribe", "paused"}, {"builder", "offline"}, {"analyst", "idle"}};
    }
    QString session() const { return tmp.path() + QStringLiteral("/taos/session"); }

    bool build() {
        const QString t = tmp.path();
        if (!bus.start() || !fake.start()) return false;
        qputenv("XDG_RUNTIME_DIR", t.toLocal8Bit());
        // a taos-messages the panel can find (never run: the dock's starter is replaced)
        QDir().mkpath(t + QStringLiteral("/bin"));
        QFile m(t + QStringLiteral("/bin/taos-messages"));
        if (!m.open(QIODevice::WriteOnly)) return false;
        m.write("#!/bin/sh\nexit 1\n");
        m.close();
        m.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        qputenv("PATH", (t + QStringLiteral("/bin:")).toLocal8Bit() + qgetenv("PATH"));
        service = bus.connect(QStringLiteral("agents-service"));
        saver = std::make_unique<FakeScreenSaver>();
        service.registerService(QStringLiteral("org.freedesktop.ScreenSaver"));
        service.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), saver.get(), QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllSignals);
        QFile w(t + QStringLiteral("/taos-window"));
        if (!w.open(QIODevice::WriteOnly)) return false;
        w.write("#!/bin/sh\n[ \"$1\" = list ] && { cat " + t.toLocal8Bit() + "/windows.json; exit 0; }\n[ \"$1\" = subscribe ] && exec sleep 600\necho '[]'\n");
        w.close();
        w.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false;
        to.themeDirs = {QStringLiteral(TAOS_THEMES_DIR)};
        to.transitionMs = 0;
        to.appearancePath = t + QStringLiteral("/appearance.json");
        to.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
        themes = new ThemeManager(theme, to);
        if (!themes->start()) return false;
        DockController::Options o;
        o.configPath = t + QStringLiteral("/dock.json");
        o.modePath = t + QStringLiteral("/desktop.json");
        QDir().mkpath(t + QStringLiteral("/applications"));
        QFile agentsApp(t + QStringLiteral("/applications/my.taos.agents.desktop"));
        if (!agentsApp.open(QIODevice::WriteOnly)) return false;
        agentsApp.write("[Desktop Entry]\nType=Application\nName=Agents\nExec=taos-agents\n");
        agentsApp.close();
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications"), t + QStringLiteral("/applications")};
        o.watch = false;
        o.engine = QStringLiteral("cli");
        o.cliProgram = t + QStringLiteral("/taos-window");
        writeWindows({});
        setConfigFile({});
        if (!signIn()) return false;
        dock = new DockController(o);
        dock->setLauncherForTests([this](const QString &p, const QStringList &a) { spawned << (QStringList{p} + a).join(QLatin1Char(' ')); });
        metrics = new DockMetrics(bus.connect(QStringLiteral("agents-metrics")));
        dock->attachMetrics(metrics);
        panel = new AgentsPanel(dock, metrics, bus.connect(QStringLiteral("agents-panel")));
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Metrics", metrics);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Agents", panel);
        limits = new LimitsPanel(dock, metrics, bus.connect(QStringLiteral("limits-panel")));
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Limits", limits);
        // What the status island reads, so that it is drawn as on a desktop (the machine is never asked).
        const auto part = [this](const char *name, const QVariantHash &values) {
            auto *map = new QQmlPropertyMap(&parts);
            map->insert(values);
            qmlRegisterSingletonInstance("Taos.Dock", 1, 0, name, map);
        };
        part("Network", {{QStringLiteral("kind"), QStringLiteral("wired")}, {QStringLiteral("strength"), 0}});
        part("Audio", {{QStringLiteral("hasOutput"), true}, {QStringLiteral("muted"), false}, {QStringLiteral("percent"), 63}});
        part("Bluetooth", {{QStringLiteral("available"), false}, {QStringLiteral("powered"), false}});
        part("Battery", {{QStringLiteral("present"), false}, {QStringLiteral("percent"), 0}, {QStringLiteral("charging"), false}});
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("dockicon"), new DockIconProvider(theme));
        manager = new DockManager(dock, engine, theme, nullptr, metrics);
        manager->setPresenceBus(bus.connect(QStringLiteral("agents-presence")));
        manager->setAgentsPanel(panel);
        manager->setLimitsPanel(limits);
        dock->start();
        manager->start();
        return true;
    }
    void destroy() {
        delete manager;
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);   // its windows, while the engine is there
        delete engine; delete limits; delete panel; delete metrics; delete dock; delete themes; delete theme; }

    bool signIn() {
        Taos::ClientOptions co;
        co.baseUrl = QUrl(fake.url());
        Taos::Session s(co);
        s.setTokenSource(new Taos::DesktopSessionTokenSource(tmp.path(), &s));
        s.signIn(QStringLiteral("alex"), QStringLiteral("hunter2-secret-pw"));
        return QTest::qWaitFor([&] { return s.state() == Taos::Session::SignedIn && QFile::exists(session()); }, 8000);
    }
    void setConfigFile(const QByteArray &extra) {
        QFile f(tmp.path() + QStringLiteral("/dock.json"));
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write("{\"pinned\":[\"foot\",\"chromium\"]" + (extra.isEmpty() ? QByteArray() : "," + extra) + "}");
    }
    void writeWindows(const QVector<WindowInfo> &w) {
        QFile f(tmp.path() + QStringLiteral("/windows.json"));
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(WindowJson::toJson(w));
    }

    static QQuickItem *findName(QQuickItem *i, const QString &name) {
        if (!i) return nullptr;
        if (i->objectName() == name && i->isVisible()) return i;
        for (QQuickItem *c : i->childItems())
            if (QQuickItem *f = findName(c, name)) return f;
        return nullptr;
    }
    QQuickView *dockView() const {
        for (QWindow *w : QGuiApplication::allWindows())
            if (w->title() == QLatin1String("taos-dock") && w->isVisible()) return static_cast<QQuickView *>(w);
        return nullptr;
    }
    QQuickView *overlay() const { return manager->overlayView(); }
    bool panelOpen() const { return overlay() && overlay()->source().fileName() == QLatin1String("AgentsPanel.qml"); }
    QQuickItem *inDock(const QString &name) const { return dockView() ? findName(dockView()->rootObject(), name) : nullptr; }
    QQuickItem *in(const QString &name) const { return panelOpen() ? findName(overlay()->rootObject(), name) : nullptr; }
    QString text(const QString &name) const { return in(name) ? in(name)->property("text").toString() : QString(); }
    static QPoint middle(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    static QString spoken(QQuickItem *i) {
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i);
        return a ? a->text(QAccessible::Name) : QString();
    }
    void click(const QString &name, Qt::MouseButton b = Qt::LeftButton) {
        QTRY_VERIFY2(in(name), qPrintable(name));
        QTest::qWait(60);   // a control just made has not been placed yet
        QTest::mouseClick(overlay(), b, Qt::NoModifier, middle(in(name)));
    }
    void clickIsland() {
        QTRY_VERIFY(inDock(QStringLiteral("dock-item:metrics:agents")));
        QQuickItem *i = inDock(QStringLiteral("dock-item:metrics:agents"));
        QTest::mouseClick(dockView(), Qt::LeftButton, Qt::NoModifier, middle(i));
    }
    void openPanel() {
        clickIsland();
        QTRY_VERIFY(panelOpen());
        QTRY_COMPARE(panel->status(), QStringLiteral("ready"));
        QTest::qWait(AgentsPanel::kSettleMs + 80);
    }
    void reset() {
        dock->closeMenu();
        QTRY_COMPARE(panel->status(), QStringLiteral("closed"));
        dock->releaseKeyboard();
        saver->set(false, service);
        fake.config({{"agents", "seed"}, {"admin", false}, {"delay_ms", 0}, {"agent_delay_ms", 0}, {"moods", usualMoods()}});
        if (!QFile::exists(session())) QVERIFY(signIn());
        writeWindows({});
        dock->engine()->refresh();
        setConfigFile({});
        dock->settings()->reload();
        QTRY_VERIFY(!metrics->locked());
        metrics->pollController();
        QTRY_COMPARE(metrics->agentsWaiting(), 1);
        QTRY_VERIFY(inDock(QStringLiteral("dock-item:metrics:agents")));
        QTest::qWait(120);
        spawned.clear();
    }
};

// A screen of the asked size (TAOS_SHOT_SIZE=WxH), else 1280x800.
#define TAOS_DOCK_AGENTS_MAIN(Test)                                                                                  \
    int main(int argc, char **argv) {                                                                                \
        static QTemporaryDir dir;                                                                                    \
        const QStringList size = qEnvironmentVariable("TAOS_SHOT_SIZE", QStringLiteral("1280x800")).split(u'x');     \
        QFile f(dir.filePath(QStringLiteral("screens.json")));                                                       \
        if (!f.open(QIODevice::WriteOnly)) return 1;                                                                 \
        f.write(QStringLiteral("{\"screens\":[{\"name\":\"test\",\"x\":0,\"y\":0,\"width\":%1,\"height\":%2,"           \
                               "\"logicalDpi\":96,\"dpr\":1}]}").arg(size.value(0), size.value(1)).toUtf8());          \
        f.close();                                                                                                   \
        qputenv("QT_QPA_PLATFORM", "offscreen:configfile=" + f.fileName().toLocal8Bit());                            \
        QGuiApplication app(argc, argv);                                                                             \
        Test t;                                                                                                      \
        return QTest::qExec(&t, argc, argv);                                                                         \
    }

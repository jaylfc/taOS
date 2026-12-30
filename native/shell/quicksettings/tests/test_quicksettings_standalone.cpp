// SPDX-License-Identifier: AGPL-3.0-or-later
// Quick settings registered outside the dock: stand-ins only, no dock.
#include <QFile>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "quickhost.h"
#include "quicktools.h"
#include "registerquicksettings.h"

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "brightness.h"
#include "displayconfig.h"
#include "displaycontroller.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "pluginregistry.h"
#include "swayrunner.h"
#include "theme.h"
#include "thememanager.h"
#include "toastsettings.h"

#include "../bar/tests/fakeaudio.h"
#include "../bar/tests/fakebluez.h"
#include "../bar/tests/fakebus.h"
#include "../bar/tests/fakenm.h"

using namespace Qt::StringLiterals;

namespace {
struct NoSway : SwayRunner {
    Result run(const QStringList &) override { Result r; r.ok = false; return r; }
};
QQuickItem *find(QQuickItem *i, const QString &name) {
    if (!i) return nullptr;
    if (i->objectName() == name) return i;
    for (QQuickItem *c : i->childItems())
        if (QQuickItem *hit = find(c, name)) return hit;
    return nullptr;
}
} // namespace

class StandaloneQuickSettings : public QObject {
    Q_OBJECT
private slots:
    void loadsAndWiresHost() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());

        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());

        PrivateBus bus;
        QVERIFY(bus.start());
        QDBusConnection srv = bus.connect(u"qs-standalone-nm"_s);
        QDBusConnection btSrv = bus.connect(u"qs-standalone-bt"_s);
        QDBusConnection cli = bus.connect(u"qs-standalone-cli"_s);
        FakeNm fakeNm(srv);
        fakeNm.addWifi(30);
        fakeNm.addAp(u"Net"_s, 80, false);
        fakeNm.setProp(WIFIDEV, DEV, u"State"_s, 100u);
        QVERIFY(srv.registerService(NM));
        FakeBluez fakeBluez(btSrv, true);
        QVERIFY(btSrv.registerService(u"org.bluez"_s));

        Network network(tmp.path() + u"/netsys"_s);
        NmClient nm(cli);
        network.attachNm(&nm);
        nm.start();
        BluezClient bluez(cli);
        bluez.start();
        FakeAudioBackend backend;
        backend.st.connected = true;
        AudioDevice sink = Fx::sink(1, u"out"_s, u"Headphones"_s);
        sink.volume = 63;
        backend.st.sinks = {sink};
        backend.st.defaultSink = sink.name;
        Audio audio(&backend);
        MenuHost menuHost(&nm, &bluez, &audio);
        Battery battery(tmp.path() + u"/nobattery"_s);
        NoSway sway;
        DisplayController display(&sway, DisplayConfigFile(tmp.path() + u"/display.json"_s));
        PluginFaces plugins(PluginRegistry::Paths::defaults(), cli);
        Brightness brightness([](const QString &, const QStringList &, const Brightness::Done &done) {
                                  QTimer::singleShot(0, [done] { done(true, {}); }); },
                              tmp.path() + u"/nobacklight"_s);
        QuickTools tools(cli, QuickTools::Person{u"ada"_s, u"Ada"_s, tmp.path(), tmp.path()},
                         [](const QString &) { return true; });
        ToastSettings notify(tmp.path() + u"/notifications.json"_s);
        QuickHost host;
        bool closed = false;
        QString ran;
        host.setCloseMenu([&] { closed = true; });
        host.setRunCommand([&](const QString &program, const QStringList &args) { ran = (program + u' ' + args.join(u' ')).trimmed(); });

        // The moved QML must not import Taos.Dock (the panel is no longer dock-owned).
        const QStringList qmls = {
            QStringLiteral(":/taos/quicksettings/qml/QuickSettings.qml"),
            QStringLiteral(":/taos/quicksettings/qml/QsMain.qml"),
            QStringLiteral(":/taos/quicksettings/qml/QsTile.qml"),
            QStringLiteral(":/taos/quicksettings/qml/QsAction.qml"),
            QStringLiteral(":/taos/quicksettings/qml/QsGlyph.qml"),
            QStringLiteral(":/taos/quicksettings/qml/QsFoot.qml"),
        };
        for (const QString &path : qmls) {
            QFile f(path);
            QVERIFY2(f.open(QIODevice::ReadOnly), qPrintable(path));
            QVERIFY2(!QString::fromUtf8(f.readAll()).contains(QStringLiteral("import Taos.Dock")),
                     qPrintable(path));
        }

        QQmlEngine engine;
        QStringList warnings;
        QObject::connect(&engine, &QQmlEngine::warnings, this, [&](const QList<QQmlError> &w) {
            for (const QQmlError &e : w) warnings << e.toString();
        });
        // Register through the real function (not by hand) so a broken registration is caught.
        registerQuickSettings(&engine, &theme, &themes, &network, &nm, &bluez, &audio, &battery,
                              &display, &plugins, &brightness, &tools, &notify, &menuHost, &host);
        QQuickView view(&engine, nullptr);
        view.setResizeMode(QQuickView::SizeRootObjectToView);
        view.setInitialProperties({{u"anchorX"_s, 200.0}, {u"anchorY"_s, 700.0}, {u"edge"_s, u"bottom"_s}});
        view.resize(1280, 720);
        view.setSource(QUrl(QStringLiteral("qrc:/taos/quicksettings/qml/QuickSettings.qml")));
        QVERIFY2(view.errors().isEmpty(), qPrintable(view.errors().isEmpty() ? QString() : view.errors().first().toString()));
        QVERIFY2(warnings.isEmpty(), qPrintable(warnings.join(u'\n')));
        view.show();
        QTest::qWait(350);

        QQuickItem *root = view.rootObject();
        QVERIFY(root);
        QQuickItem *wifi = find(root, u"tile-wifi-toggle"_s);
        QVERIFY(wifi);
        QVERIFY(wifi->isVisible());
        // A tap on a tile reaches the stand-in.
        const bool before = nm.wifiEnabled();
        const QPoint p = wifi->mapToScene(QPointF(wifi->width() / 2, wifi->height() / 2)).toPoint();
        QTest::mouseClick(&view, Qt::LeftButton, {}, p);
        QTest::qWait(200);
        QCOMPARE(nm.wifiEnabled(), !before);

        // Host.closeMenu() reaches the owner.
        QQuickItem *lock = find(root, u"foot-lock"_s);
        QVERIFY(lock);
        QMetaObject::invokeMethod(lock, "clicked");
        QTest::qWait(100);
        QVERIFY(closed);
        QCOMPARE(ran, u"loginctl lock-session"_s);
    }
};

QTEST_MAIN(StandaloneQuickSettings)
#include "test_quicksettings_standalone.moc"

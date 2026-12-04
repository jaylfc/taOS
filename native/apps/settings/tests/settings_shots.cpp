// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders every first-cut page offscreen, in graphite dark and light, against fake engines and temp folders.
//   settings_shots <outdir>
#include <QDir>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QTest>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"

#include "fakebluez.h"
#include "rig.h"
#include "storeengine.h"

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);

    // A scripted BlueZ on a private bus: Bluetooth looks the way it does on a real desktop, with the
    // AirPods paired and connected. Nothing here talks to the person's own buses.
    PrivateBus bus;
    if (!bus.start()) { qWarning("no dbus-daemon"); return 1; }
    QDBusConnection bzConn = bus.connect(QStringLiteral("fakebz"));
    FakeBluez bz(bzConn);
    bz.addDevice("05", "AirPods Pro", true, true, -40);
    bz.setKind("05", "audio-headset", {UUID_A2DP_SINK, UUID_HFP, UUID_AAP});
    bz.addDevice("02", "Studio Headphones", true, false, -60, 70);
    bz.setKind("02", "audio-headphones", {UUID_A2DP_SINK});
    bz.addDevice("01", "Keyboard K380", true, true, -50, 90);
    bzConn.registerService(BZ);
    Rig rig(QStringLiteral("two.json"), true, bus.address());
    // Something to look at on the pages that depend on live state.
    {
        QFile f(rig.path("config/taos/dock.json"));
        f.open(QIODevice::WriteOnly);
        f.write("{\"position\":\"bottom\",\"autohide\":true,\"magnify\":true,\"size\":\"medium\"}");
        QFile d(rig.path("config/taos/desktop.json"));
        d.open(QIODevice::WriteOnly);
        d.write("{\"default\":\"desktop\",\"workspaces\":{\"2\":\"tiling\"}}");
    }
    QTest::qWait(400);

    Taos::Session session{Taos::ClientOptions()};
    Taos::registerQmlTypes();
    Taos::Store::registerStoreQmlTypes();
    Taos::AppContext context(&session, QStringLiteral("my.taos.settings"));
    context.setStyle(rig.ctx->style());
    QQmlApplicationEngine engine;
    context.setEngine(&engine);
    qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
    qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
    engine.addImportPath(QStringLiteral("qrc:/taos/qml"));
    engine.load(QUrl(QStringLiteral("qrc:/my.taos.settings/Main.qml")));
    if (engine.rootObjects().isEmpty()) return 1;
    auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    w->resize(900, 640);
    w->show();
    QTest::qWait(500);

    int failures = 0;
    // A pair of AirPods, as the AirPods engine would report them (the engine is tested in shell/bluetooth).
    auto airpods = [&](const QString &phase) {
        rig.ctx->airpods()->applyState(QVariantMap{
            {"present", true}, {"device", "/org/bluez/hci0/dev_05"}, {"name", "AirPods Pro"}, {"modelName", "AirPods Pro 2"},
            {"phase", phase}, {"headset", false}, {"left", 80}, {"right", 75}, {"case", -1}, {"headsetLevel", -1},
            {"leftCharging", false}, {"rightCharging", true}, {"caseCharging", false}, {"headsetCharging", false},
            {"modes", QStringList{"off", "anc", "transparency", "adaptive"}}, {"mode", "anc"}, {"pendingMode", ""},
            {"conversationSupported", true}, {"conversation", true}, {"earLeft", "in-ear"}, {"earRight", "in-ear"},
            {"autoPause", true}, {"error", ""}});
    };
    auto shot = [&](const QString &name) {
        QTest::mouseMove(w, QPoint(w->width() - 4, w->height() - 4));  // no hover tooltip in the picture
        QTest::qWait(450);
        const QImage img = w->grabWindow();
        if (img.isNull() || !img.save(out + QLatin1Char('/') + name + QStringLiteral(".png"))) { qWarning("cannot save %s", qPrintable(name)); ++failures; }
    };
    const QStringList sections = {QStringLiteral("appearance"), QStringLiteral("display"), QStringLiteral("dock"), QStringLiteral("desktop"),
                                  QStringLiteral("sound"), QStringLiteral("network"), QStringLiteral("apps"), QStringLiteral("about")};
    for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
        rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
        for (const QString &s : sections) {
            rig.ctx->nav()->navigate(s);
            shot(s + QLatin1Char('-') + mode);
        }
        rig.ctx->nav()->navigate(QStringLiteral("dock"), QStringLiteral("dock.autohide"));
        shot(QStringLiteral("deeplink-dock-autohide-") + mode);
        rig.ctx->nav()->setQuery(QStringLiteral("zoom"));
        shot(QStringLiteral("search-zoom-") + mode);
        rig.ctx->nav()->setQuery(QStringLiteral("qqq"));
        shot(QStringLiteral("search-empty-") + mode);
        rig.ctx->nav()->setQuery(QString());
        // the 10 second "Keep this setting?" bar
        rig.ctx->nav()->navigate(QStringLiteral("display"));
        DisplayController *c = rig.ctx->display()->controller();
        const QVariantMap o = c->outputs().first().toMap();
        for (const QVariant &v : o.value(QStringLiteral("rates")).toList())
            if (!v.toMap().value(QStringLiteral("current")).toBool()) { c->setRefresh(o.value(QStringLiteral("name")).toString(), v.toMap().value(QStringLiteral("mHz")).toInt()); break; }
        shot(QStringLiteral("display-keep-") + mode);
        c->revert();
    }
    // AirPods on the network page, at the default size and at the narrowest window (the rows stack).
    for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
        rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
        airpods(QStringLiteral("ready"));
        rig.ctx->nav()->navigate(QStringLiteral("network"), QStringLiteral("network.airpods"));
        w->resize(900, 640);
        shot(QStringLiteral("network-airpods-") + mode);
        w->resize(640, 900);
        shot(QStringLiteral("network-airpods-narrow-") + mode);
        w->resize(900, 640);
    }
    airpods(QStringLiteral("connecting"));
    shot(QStringLiteral("network-airpods-connecting-light"));
    {
        bool seen = false;
        // The page sits in a Loader: walk the visual tree rather than QObject children.
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->objectName() == QStringLiteral("settingsAirPods") && i->isVisible()) seen = true;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(w->contentItem());
        if (!seen) { qWarning("the AirPods group is not on the network page"); ++failures; }
    }
    rig.ctx->airpods()->applyState(QVariantMap{{"present", false}});
    rig.ctx->themes()->choose(QStringLiteral("graphite-ice"), QStringLiteral("dark"));
    rig.ctx->nav()->navigate(QStringLiteral("appearance"));
    shot(QStringLiteral("appearance-graphite-ice-dark"));
    rig.ctx->themes()->choose(QStringLiteral("graphite-warm"), QStringLiteral("light"));
    shot(QStringLiteral("appearance-graphite-warm-light"));
    return failures ? 2 : 0;
}
// SPDX-License-Identifier: AGPL-3.0-or-later
// Renders every first-cut page offscreen, in graphite dark and light, against fake engines and temp folders.
//   settings_shots <outdir> [<plugin package> <state.json>]   (the plugin's panel, fed the state by hand)
#include <QDir>
#include <QFontDatabase>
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
#include <QJsonDocument>
#include <QJsonObject>
#include "rig.h"
#include "storeengine.h"

int main(int argc, char *argv[])
{
    // TAOS_SHOTS_RHI=1 draws with the graphics renderer on your own X or Wayland test server, never a live session
    if (!qEnvironmentVariableIsSet("TAOS_SHOTS_RHI")) {
        qputenv("QT_QPA_PLATFORM", "offscreen");
        qputenv("QT_QUICK_BACKEND", "software");
    }
    QGuiApplication app(argc, argv);
    QFontDatabase::families();   // read the fonts now: the rig moves HOME, and a person's Inter goes with it
    const QString out = argc > 1 ? QString::fromLocal8Bit(argv[1]) : QDir::currentPath();
    QDir().mkpath(out);

    // A scripted BlueZ on a private bus: Bluetooth looks the way it does on a real desktop. Nothing here
    // talks to the person's own buses.
    PrivateBus bus;
    if (!bus.start()) { qWarning("no dbus-daemon"); return 1; }
    QDBusConnection bzConn = bus.connect(QStringLiteral("fakebz"));
    FakeBluez bz(bzConn);
    bz.addDevice("05", "AirPods Pro", true, true, -40);
    bz.setKind("05", "audio-headset", {UUID_A2DP_SINK, UUID_HFP});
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
        QFile n(rig.path("config/taos/notifications.json"));
        n.open(QIODevice::WriteOnly);
        n.write("{\"timeout\":8,\"muted\":[\"slack\"],\"apps\":{\"org.mozilla.thunderbird\":\"Thunderbird\",\"slack\":\"Slack\",\"decisions\":\"Decisions\"}}");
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
    // A plugin's settings.panel, installed into the temporary plugins folder, with its engine's state fed by hand.
    PluginFace *pluginFace = nullptr;
    if (argc > 3) {
        QString e;
        if (!rig.ctx->plugins()->registry()->install(QString::fromLocal8Bit(argv[2]), &e)) { qWarning("plugin: %s", qPrintable(e)); return 1; }
        rig.ctx->plugins()->registry()->reload();
        QTest::qWait(200);
        pluginFace = rig.ctx->plugins()->faces().value(0);
        QFile st(QString::fromLocal8Bit(argv[3]));
        if (!pluginFace || !st.open(QIODevice::ReadOnly)) { qWarning("plugin state"); return 1; }
        pluginFace->applyState(QJsonDocument::fromJson(st.readAll()).object().toVariantMap());
    }
    auto shot = [&](const QString &name) {
        QTest::mouseMove(w, QPoint(w->width() - 4, w->height() - 4));  // no hover tooltip in the picture
        QTest::qWait(450);
        const QImage img = w->grabWindow();
        if (img.isNull() || !img.save(out + QLatin1Char('/') + name + QStringLiteral(".png"))) { qWarning("cannot save %s", qPrintable(name)); ++failures; }
    };
    const QStringList sections = {QStringLiteral("appearance"), QStringLiteral("display"), QStringLiteral("lock"), QStringLiteral("dock"), QStringLiteral("notifications"), QStringLiteral("desktop"),
                                  QStringLiteral("sound"), QStringLiteral("network"), QStringLiteral("controller"), QStringLiteral("apps"), QStringLiteral("defaultapps"), QStringLiteral("about")};
    for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
        rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
        for (const QString &s : sections) {
            rig.ctx->nav()->navigate(s);
            shot(s + QLatin1Char('-') + mode);
        }
        rig.ctx->nav()->navigate(QStringLiteral("dock"), QStringLiteral("dock.autohide"));
        shot(QStringLiteral("deeplink-dock-autohide-") + mode);
        rig.ctx->nav()->navigate(QStringLiteral("dock"), QStringLiteral("dock.previewDelay"));
        shot(QStringLiteral("deeplink-dock-previews-") + mode);
        // Lock and screen: the advanced group opens for a deep link, at narrow desktop width, and at phone width.
        rig.ctx->nav()->navigate(QStringLiteral("lock"), QStringLiteral("lock.keepOnMedia"));
        shot(QStringLiteral("lock-advanced-") + mode);
        rig.ctx->nav()->navigate(QStringLiteral("lock"), QStringLiteral("lock.beamCpu"));
        shot(QStringLiteral("lock-beams-") + mode);
        w->resize(640, 640);
        rig.ctx->nav()->navigate(QStringLiteral("appearance"));
        rig.ctx->nav()->navigate(QStringLiteral("lock"));
        shot(QStringLiteral("lock-narrow-") + mode);
        w->resize(390, 780);
        w->setProperty("inDetail", false);
        shot(QStringLiteral("sections-phone-") + mode);
        rig.ctx->nav()->navigate(QStringLiteral("appearance"));
        rig.ctx->nav()->navigate(QStringLiteral("lock"));
        w->setProperty("inDetail", true);
        shot(QStringLiteral("lock-phone-") + mode);
        rig.ctx->nav()->navigate(QStringLiteral("lock"), QStringLiteral("lock.beamCpu"));
        shot(QStringLiteral("lock-beams-phone-") + mode);
        w->resize(900, 640);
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

    // Default apps: one row empty, one "Different apps", at 1100 and 390 wide.
    {
        const QString appsDir = rig.path("data/applications");
        QDir().mkpath(appsDir);
        auto putDesktop = [&](const QString &id, const QString &name, const QString &mimeTypes) {
            QFile f(appsDir + u'/' + id);
            if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate))
                return;
            f.write(QStringLiteral("[Desktop Entry]\nType=Application\nName=%1\nExec=%2\nIcon=%3\nMimeType=%4\n")
                        .arg(name, name.toLower(), name.toLower(), mimeTypes).toUtf8());
        };
        putDesktop(QStringLiteral("browser.desktop"), QStringLiteral("Web Browser"), QStringLiteral("x-scheme-handler/http;x-scheme-handler/https;text/html;"));
        putDesktop(QStringLiteral("pics-a.desktop"), QStringLiteral("Photo View"), QStringLiteral("image/png;image/jpeg;"));
        putDesktop(QStringLiteral("pics-b.desktop"), QStringLiteral("Gallery"), QStringLiteral("image/png;image/jpeg;"));
        QFile mime(rig.path("config/mimeapps.list"));
        QDir().mkpath(QFileInfo(mime.fileName()).absolutePath());
        if (mime.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
            mime.write("[Default Applications]\nx-scheme-handler/https=browser.desktop;\nimage/png=pics-a.desktop;\nimage/jpeg=pics-b.desktop;\n");
            mime.close();
        }
        qputenv("XDG_DATA_DIRS", rig.path("no-system-apps").toUtf8());
        rig.ctx->defaults()->reload();
        for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
            rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
            w->resize(1100, 800);
            rig.ctx->nav()->navigate(QStringLiteral("defaultapps"));
            shot(QStringLiteral("defaultapps-") + mode);
            w->resize(390, 780);
            w->setProperty("inDetail", true);
            rig.ctx->nav()->navigate(QStringLiteral("defaultapps"));
            shot(QStringLiteral("defaultapps-phone-") + mode);
        }
        w->resize(900, 640);
    }
    if (pluginFace) {
        for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
            rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
            rig.ctx->nav()->navigate(QStringLiteral("network"), QStringLiteral("network.bluetooth"));
            w->resize(900, 640);
            QTest::qWait(300);
            // scroll to the plugin's panel
            std::function<QQuickItem *(QQuickItem *)> find = [&](QQuickItem *i) -> QQuickItem * {
                if (i->objectName() == QStringLiteral("pluginPanel") && i->isVisible()) return i;
                for (QQuickItem *c : i->childItems()) if (QQuickItem *f = find(c)) return f;
                return nullptr;
            };
            QQuickItem *panel = find(w->contentItem());
            if (!panel) { qWarning("the plugin panel is not on the network page"); ++failures; }
            // Plugin-supplied strings are text, never markup: every Text in the panel is PlainText.
            std::function<void(QQuickItem *)> plain = [&](QQuickItem *i) {
                if (i->inherits("QQuickText") && !i->property("text").toString().isEmpty() && i->property("textFormat").toInt() != 0) {  // (a control's empty placeholder is not plugin text)
                    qWarning("not plain text in the plugin panel: %s", qPrintable(i->property("text").toString()));
                    ++failures;
                }
                for (QQuickItem *c : i->childItems()) plain(c);
            };
            if (panel) plain(panel);
            for (QQuickItem *p = panel; p; p = p->parentItem())
                if (p->inherits("QQuickFlickable")) { p->setProperty("contentY", panel->mapToItem(p->childItems().value(0), QPointF(0, 0)).y() - 24); break; }
            shot(QStringLiteral("plugin-panel-") + mode);
            w->resize(640, 900);
            QTest::qWait(300);
            for (QQuickItem *p = panel; p; p = p->parentItem())
                if (p->inherits("QQuickFlickable")) { p->setProperty("contentY", panel->mapToItem(p->childItems().value(0), QPointF(0, 0)).y() - 24); break; }
            shot(QStringLiteral("plugin-panel-narrow-") + mode);
            w->resize(900, 640);
            rig.ctx->nav()->navigate(QStringLiteral("apps"), QStringLiteral("apps.plugins"));
            shot(QStringLiteral("plugins-list-") + mode);
        }
    }
    // Network and Bluetooth with paired devices, at the default size and at the narrowest window.
    for (const QString &mode : {QStringLiteral("dark"), QStringLiteral("light")}) {
        rig.ctx->themes()->choose(QStringLiteral("graphite"), mode);
        rig.ctx->nav()->navigate(QStringLiteral("network"), QStringLiteral("network.bluetooth"));
        w->resize(900, 640);
        shot(QStringLiteral("network-bluetooth-") + mode);
        w->resize(640, 900);
        shot(QStringLiteral("network-bluetooth-narrow-") + mode);
        w->resize(900, 640);
    }
    rig.ctx->themes()->choose(QStringLiteral("graphite-ice"), QStringLiteral("dark"));
    rig.ctx->nav()->navigate(QStringLiteral("appearance"));
    shot(QStringLiteral("appearance-graphite-ice-dark"));
    rig.ctx->themes()->choose(QStringLiteral("graphite-warm"), QStringLiteral("light"));
    shot(QStringLiteral("appearance-graphite-warm-light"));
    return failures ? 2 : 0;
}

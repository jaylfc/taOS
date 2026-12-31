// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QAccessible>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QSignalSpy>
#include <QtQml/qqml.h>
#include <QtTest>
#include <QLocalServer>
#include <QLocalSocket>

#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"
#include "instance.h"
#include "kscreenrunner.h"
#include "rig.h"
#include "storeengine.h"

using namespace TaosSettings;

static QJsonObject readJson(const QString &p)
{
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).object() : QJsonObject();
}
static void writeText(const QString &p, const QByteArray &t)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
    f.write(t);
}

class TestSettings : public QObject {
    Q_OBJECT
private slots:
    // ---- catalog and search -----------------------------------------------------------------
    void catalogIsConsistent() {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QSet<QString> ids;
        for (const SettingEntry &s : c->settingList()) {
            QVERIFY2(!ids.contains(s.id), qPrintable(s.id));
            ids << s.id;
            QVERIFY2(c->hasSection(s.section), qPrintable(s.id));
            QVERIFY(!s.title.isEmpty());
        }
        QSet<QString> secs;
        for (const SectionEntry &s : c->sectionList()) { QVERIFY(!secs.contains(s.id)); secs << s.id; QVERIFY(!s.component.isEmpty()); }
        QVERIFY(c->sectionList().size() >= 7);
    }
    void searchFindsSettingsByTitleAndKeyword() {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        auto ids = [&](const QString &q) { QStringList l; for (const QVariant &v : c->search(q)) l << v.toMap()["id"].toString(); return l; };
        QVERIFY(c->search(QString()).isEmpty());
        QVERIFY(c->search(QStringLiteral("   ")).isEmpty());
        QCOMPARE(ids(QStringLiteral("dark")).first(), QStringLiteral("appearance.mode"));           // keyword
        QVERIFY(ids(QStringLiteral("wifi")).contains(QStringLiteral("network.wifi")));
        QVERIFY(ids(QStringLiteral("magnification")).contains(QStringLiteral("dock.magnify")));
        QVERIFY(ids(QStringLiteral("zoom")).contains(QStringLiteral("display.scale")));             // keyword of another setting
        QVERIFY(ids(QStringLiteral("zoom")).contains(QStringLiteral("dock.magnify")));
        QVERIFY(ids(QStringLiteral("mic mute")).contains(QStringLiteral("sound.inputMute")));        // two words, both needed
        QVERIFY(!ids(QStringLiteral("mic mute")).contains(QStringLiteral("dock.size")));
        QVERIFY(ids(QStringLiteral("qqqzzz")).isEmpty());
        // a title match beats a keyword match
        const auto vol = c->search(QStringLiteral("volume"));
        QVERIFY(!vol.isEmpty());
        QCOMPARE(vol.first().toMap()["id"].toString(), QStringLiteral("sound.volume"));
        // sections are results too
        QCOMPARE(c->search(QStringLiteral("bluetooth")).first().toMap()["section"].toString(), QStringLiteral("network"));
    }
    // Plugins in Settings: listed with their notices, their settings.panel offered to the network page,
    // switched and removed through the same registry the bar and taos-plugins use.
    void pluginsAreListedSwitchedAndRemoved() {
        Rig rig;
        auto pkg = [&](const QString &id, const QString &api) {
            const QString dir = rig.path("pkgs/") + id;
            QDir().mkpath(dir + "/bin");
            QFile e(dir + "/bin/engine");
            e.open(QIODevice::WriteOnly);
            e.write("#!/bin/sh\nexit 0\n");
            e.close();
            e.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
            QFile m(dir + "/manifest.json");
            m.open(QIODevice::WriteOnly);
            m.write(QStringLiteral(R"({"schemaVersion":1,"id":"%1","name":"Demo","version":"1.0","taos_api":"%2","signature":"local",
              "extends":["settings.panel"],"engine":{"exec":"bin/engine"},"actions":{"setOn":"b"},
              "settings.panel":{"title":"Demo","page":"network","section":[{"type":"toggle","title":"On","bind":"on","action":"setOn"}]}})")
                        .arg(id, api).toUtf8());
            return dir;
        };
        PluginFaces *p = rig.ctx->plugins();
        QVERIFY(p->installed().isEmpty());
        QVERIFY(p->registry()->install(pkg("org.example.demo", "1.0")));
        QVERIFY(p->registry()->install(pkg("org.example.future", "1.9")));
        p->registry()->reload();
        QCOMPARE(p->installed().size(), 2);
        QCOMPARE(p->settingsFaces("network").size(), 1);  // the unsupported one draws nothing
        QString notice;
        for (const QVariant &v : p->installed()) if (v.toMap()["id"] == "org.example.future") notice = v.toMap()["notice"].toString();
        QVERIFY2(notice.contains("needs an update"), qPrintable(notice));
        p->setEnabled("org.example.demo", false);  // no host on this bus: straight on the files
        QTRY_VERIFY(p->settingsFaces("network").isEmpty());
        p->remove("org.example.demo");
        QTRY_COMPARE(p->installed().size(), 1);
        QVERIFY(!QFileInfo::exists(rig.path("data/taos/plugins/org.example.demo")));
        QCOMPARE(rig.ctx->catalog()->search(QStringLiteral("plugin")).first().toMap()["id"].toString(), QStringLiteral("apps.plugins"));
    }
    void pluginSectionsSlotIn() {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        c->addSection({QStringLiteral("plug"), QStringLiteral("Printers"), QStringLiteral("about"), QStringLiteral("Plug.qml"), {QStringLiteral("print")}});
        c->addSetting({QStringLiteral("plug.default"), QStringLiteral("plug"), QStringLiteral("Default printer"), QString(), {}});
        QCOMPARE(c->search(QStringLiteral("print")).first().toMap()["section"].toString(), QStringLiteral("plug"));
        QCOMPARE(c->component(QStringLiteral("plug")), QStringLiteral("Plug.qml"));
    }

    // ---- navigation and deep links ------------------------------------------------------------
    void deepLinks() {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        Navigator n(c.get());
        QCOMPARE(n.section(), QStringLiteral("appearance"));
        QSignalSpy reveal(&n, &Navigator::revealRequested);
        QVERIFY(n.applyArguments({QStringLiteral("--section"), QStringLiteral("dock"), QStringLiteral("--setting"), QStringLiteral("dock.autohide")}));
        QCOMPARE(n.section(), QStringLiteral("dock"));
        QCOMPARE(n.setting(), QStringLiteral("dock.autohide"));
        QCOMPARE(reveal.size(), 1);
        QVERIFY(n.applyArguments({QStringLiteral("--section=sound")}));
        QCOMPARE(n.section(), QStringLiteral("sound"));
        QVERIFY(n.setting().isEmpty());
        QVERIFY(n.applyArguments({QStringLiteral("--setting=network.wifi")}));    // a setting alone implies its section
        QCOMPARE(n.section(), QStringLiteral("network"));
        QVERIFY(!n.applyArguments({QStringLiteral("--section"), QStringLiteral("nope")}));
        QCOMPARE(n.section(), QStringLiteral("network"));                           // unchanged
        QVERIFY(!n.navigate(QStringLiteral("dock"), QStringLiteral("sound.volume"))); // setting of another section
        QVERIFY(n.applyArguments({QStringLiteral("--search"), QStringLiteral("dark")}));
        QCOMPARE(n.query(), QStringLiteral("dark"));
        QVERIFY(n.navigate(QStringLiteral("about")));
        QVERIFY(n.query().isEmpty());                                               // choosing a page leaves the search
    }
    void singleInstanceForwardsArguments() {
        QTemporaryDir run;
        qputenv("XDG_RUNTIME_DIR", run.path().toUtf8());
        InstanceGuard first;
        QVERIFY(first.socketPath().startsWith(run.path() + "/taos/"));
        QCOMPARE(QFileInfo(run.path() + "/taos").permissions() & (QFile::ReadGroup | QFile::ReadOther | QFile::ExeOther), QFileDevice::Permissions());
        QVERIFY(first.acquire({}));
        QSignalSpy got(&first, &InstanceGuard::activated);
        bool second = true;
        QTimer::singleShot(0, this, [&] { InstanceGuard other; second = other.acquire({QStringLiteral("--section"), QStringLiteral("display")}); });
        QTRY_COMPARE_WITH_TIMEOUT(got.size(), 1, 5000);
        QVERIFY(!second);
        QCOMPARE(got.first().first().toStringList(), (QStringList{QStringLiteral("--section"), QStringLiteral("display")}));
    }

    // ---- appearance (the theme engine) ---------------------------------------------------------
    void appearanceRoundTripAndExternalChange() {
        Rig r;
        ThemeManager *t = r.ctx->themes();
        const QString file = r.path("config/taos/appearance.json");
        QVERIFY(!t->themes().isEmpty());
        QCOMPARE(t->palettes().size(), 5);
        QVERIFY(t->setMode(QStringLiteral("light")));
        QCOMPARE(readJson(file)["mode"].toString(), QStringLiteral("light"));
        QCOMPARE(t->variant(), QStringLiteral("light"));
        QVERIFY(t->setTheme(QStringLiteral("graphite-warm")));
        QCOMPARE(readJson(file)["theme"].toString(), QStringLiteral("graphite"));
        QCOMPARE(readJson(file)["palette"].toString(), QStringLiteral("graphite-warm"));
        QVERIFY(!t->setTheme(QStringLiteral("no-such-theme")));
        // what `taos-theme set` does from a terminal shows up live
        QSignalSpy sp(t, &ThemeManager::appearanceChanged);
        writeText(file, "{\"theme\":\"graphite-ice\",\"mode\":\"dark\"}");
        QTRY_COMPARE_WITH_TIMEOUT(t->paletteId(), QStringLiteral("graphite-ice"), 5000);
        QCOMPARE(t->mode(), QStringLiteral("dark"));
        QVERIFY(!sp.isEmpty());
    }

    // ---- dock ----------------------------------------------------------------------------------
    void dockRoundTripKeepsOtherKeys() {
        Rig r;
        const QString file = r.path("config/taos/dock.json");
        writeText(file, "{\"position\":\"left\",\"pinned\":[\"a.desktop\",\"b.desktop\"],\"outputs\":\"all\"}");
        DockSettings *d = r.ctx->dock();
        d->file()->reload();
        QCOMPARE(d->position(), QStringLiteral("left"));
        QVERIFY(d->set(QStringLiteral("autohide"), true));
        QVERIFY(d->set(QStringLiteral("size"), QStringLiteral("large")));
        QVERIFY(d->set(QStringLiteral("hideInTiling"), false));
        const QJsonObject o = readJson(file);
        QCOMPARE(o["autohide"].toBool(), true);
        QCOMPARE(o["size"].toString(), QStringLiteral("large"));
        QCOMPARE(o["hideInTiling"].toBool(), false);
        QCOMPARE(o["pinned"].toArray().size(), 2);                      // not ours: survives
        QCOMPARE(o["outputs"].toString(), QStringLiteral("all"));
        QVERIFY(!d->set(QStringLiteral("position"), QStringLiteral("top")));
        QVERIFY(!d->set(QStringLiteral("size"), QStringLiteral("huge")));
        QVERIFY(!d->set(QStringLiteral("nope"), 1));
        QCOMPARE(d->position(), QStringLiteral("left"));
    }
    void dockWindowPreviews() {
        Rig r;
        const QString file = r.path("config/taos/dock.json");
        DockSettings *d = r.ctx->dock();
        QCOMPARE(d->property("previews").toBool(), true);          // nothing said: on
        QCOMPARE(d->property("previewDelay").toInt(), 450);
        writeText(file, "{\"previews\":\"maybe\",\"previewDelay\":9000}");
        d->file()->reload();
        QCOMPARE(d->property("previews").toBool(), true);          // broken: on, at the usual delay
        QCOMPARE(d->property("previewDelay").toInt(), 450);
        QVERIFY(d->set(QStringLiteral("previews"), false));
        QVERIFY(d->set(QStringLiteral("previewDelay"), 900));
        QVERIFY(!d->set(QStringLiteral("previewDelay"), 5000));
        QCOMPARE(readJson(file)["previews"].toBool(), false);
        QCOMPARE(readJson(file)["previewDelay"].toInt(), 900);
    }
    void dockPreviewPictures() {
        Rig r;
        const QString file = r.path("config/taos/dock.json");
        DockSettings *d = r.ctx->dock();
        QCOMPARE(d->property("previewPictures").toBool(), true);   // nothing said: on
        writeText(file, "{\"previewPictures\":\"maybe\"}");
        d->file()->reload();
        QCOMPARE(d->property("previewPictures").toBool(), true);   // broken: on
        QVERIFY(d->set(QStringLiteral("previewPictures"), false));
        QCOMPARE(d->property("previewPictures").toBool(), false);
        QCOMPARE(readJson(file)["previewPictures"].toBool(), false);
        QVERIFY(d->set(QStringLiteral("previewPictures"), true));
        QCOMPARE(d->property("previewPictures").toBool(), true);
        QCOMPARE(readJson(file)["previewPictures"].toBool(), true);
    }
    void dockDefaultsAndExternalChange() {
        Rig r;
        DockSettings *d = r.ctx->dock();
        QCOMPARE(d->position(), QStringLiteral("bottom"));
        QCOMPARE(d->size(), 28);   // nothing said: the dock's own default, small
        QVERIFY(d->hideInTiling());
        QVERIFY(!d->magnify());
        QSignalSpy sp(d, &DockSettings::changed);
        writeText(r.path("config/taos/dock.json"), "{\"position\":\"right\",\"magnify\":true}");   // `taos-dock set` from a terminal
        QTRY_COMPARE_WITH_TIMEOUT(d->position(), QStringLiteral("right"), 5000);
        QVERIFY(d->magnify());
        QVERIFY(!sp.isEmpty());
        writeText(r.path("config/taos/dock.json"), "not json");
        QTRY_VERIFY_WITH_TIMEOUT(!d->errorText().isEmpty(), 5000);
        QCOMPARE(d->position(), QStringLiteral("bottom"));   // defaults while the file is unreadable
    }

    // The sliders write pixels and a level; while dragging they only tell the running dock.
    void dockSlidersPreviewThenWriteOnce() {
        Rig r;
        QTemporaryDir run;
        qputenv("XDG_RUNTIME_DIR", run.path().toUtf8());
        QDir().mkpath(run.path() + "/taos-shell");
        QLocalServer server;
        QVERIFY(server.listen(run.path() + "/taos-shell/dock.sock"));
        QStringList heard;
        connect(&server, &QLocalServer::newConnection, this, [&] {
            while (QLocalSocket *s = server.nextPendingConnection())
                connect(s, &QLocalSocket::readyRead, this, [&heard, s] { heard << QString::fromUtf8(s->readAll()).trimmed(); });
        });
        const QString file = r.path("config/taos/dock.json");
        const QByteArray text = "{\"size\":\"small\",\"magnify\":true}";
        writeText(file, text);
        DockSettings *d = r.ctx->dock();
        d->file()->reload();
        QCOMPARE(d->property("size").toInt(), 28);
        QCOMPARE(d->property("magnify").toInt(), 55);
        QVERIFY(QMetaObject::invokeMethod(d, "preview", Q_ARG(QString, "size"), Q_ARG(int, 40)));
        QTRY_VERIFY(heard.contains("preview size 40"));
        auto contents = [&] { QFile f(file); return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray(); };
        QCOMPARE(contents(), text);
        QVERIFY(d->set(QStringLiteral("size"), 28));        // released where it started: the word stays
        QCOMPARE(contents(), text);
        QVERIFY(d->set(QStringLiteral("size"), 40));
        QVERIFY(d->set(QStringLiteral("magnify"), 70));
        QCOMPARE(readJson(file)["size"].toInt(), 40);
        QCOMPARE(readJson(file)["magnify"].toInt(), 70);
        QTRY_VERIFY(heard.contains("preview end"));
        QVERIFY(!d->set(QStringLiteral("size"), 65));
        QVERIFY(!d->set(QStringLiteral("magnify"), 101));
    }

    // ---- notifications (taos-toasts' notifications.json) ------------------------------------------
    void notificationsSectionAndSearch() {
        std::unique_ptr<Catalog> c(Catalog::withBuiltins());
        QVERIFY(c->hasSection(QStringLiteral("notifications")));
        auto ids = [&](const QString &q) { QStringList l; for (const QVariant &v : c->search(q)) l << v.toMap()["id"].toString(); return l; };
        QVERIFY(ids(QStringLiteral("do not disturb")).contains(QStringLiteral("notifications.dnd")));
        QVERIFY(ids(QStringLiteral("popup")).contains(QStringLiteral("notifications.position")));
        QVERIFY(ids(QStringLiteral("mute")).contains(QStringLiteral("notifications.apps")));
    }
    void notificationsRoundTripAndExternalChange() {
        Rig r;
        const QString file = r.path("config/taos/notifications.json");
        writeText(file, "{\"apps\":{\"slack\":\"Slack\",\"org.example.mail\":\"Mail\"},\"future\":1}");
        QObject *n = r.ctx->property("notifications").value<QObject *>();
        QVERIFY2(n, "Settings exposes no notifications object");
        QMetaObject::invokeMethod(n, "reload");
        QCOMPARE(n->property("position").toString(), QStringLiteral("top-right"));
        bool ok = false;
        QMetaObject::invokeMethod(n, "set", Q_RETURN_ARG(bool, ok), Q_ARG(QString, QStringLiteral("dnd")), Q_ARG(QVariant, true));
        QVERIFY(ok);
        QMetaObject::invokeMethod(n, "set", Q_RETURN_ARG(bool, ok), Q_ARG(QString, QStringLiteral("position")), Q_ARG(QVariant, QStringLiteral("bottom-left")));
        QVERIFY(ok);
        QMetaObject::invokeMethod(n, "setMuted", Q_RETURN_ARG(bool, ok), Q_ARG(QString, QStringLiteral("slack")), Q_ARG(bool, true));
        QVERIFY(ok);
        const QJsonObject o = readJson(file);
        QCOMPARE(o["dnd"].toBool(), true);
        QCOMPARE(o["position"].toString(), QStringLiteral("bottom-left"));
        QCOMPARE(o["muted"].toArray().first().toString(), QStringLiteral("slack"));
        QCOMPARE(o["future"].toInt(), 1);                                     // not ours: survives
        QCOMPARE(n->property("apps").toList().size(), 2);
        writeText(file, "{\"timeout\":15}");                                // `taos-toasts set timeout 15`
        QTRY_COMPARE_WITH_TIMEOUT(n->property("timeout").toInt(), 15, 5000);
        QCOMPARE(n->property("dnd").toBool(), false);
    }

    // ---- desktop and windows -------------------------------------------------------------------
    void desktopModes() {
        Rig r;
        DesktopSettings *d = r.ctx->desktop();
        QCOMPARE(d->defaultMode(), QStringLiteral("desktop"));
        QVERIFY(d->setDefaultMode(QStringLiteral("tiling")));
        QCOMPARE(readJson(r.path("config/taos/desktop.json"))["default"].toString(), QStringLiteral("tiling"));
        QVERIFY(!d->setDefaultMode(QStringLiteral("floaty")));
        writeText(r.path("config/taos/desktop.json"), "{\"default\":\"desktop\",\"workspaces\":{\"2\":\"tiling\",\"1\":\"desktop\"}}");
        QTRY_COMPARE_WITH_TIMEOUT(d->workspaces().size(), 2, 5000);
        QCOMPARE(d->workspaces().first().toMap()["name"].toString(), QStringLiteral("1"));
        QVERIFY(d->useDefaultFor(QStringLiteral("2")));
        QCOMPARE(d->workspaces().size(), 1);
        QCOMPARE(readJson(r.path("config/taos/desktop.json"))["workspaces"].toObject().size(), 1);
        QVERIFY(!r.ctx->shortcuts().isEmpty());
    }

    // ---- display: the engine's trial, with a fake compositor and a fake clock -----------------
    void displayRevertsAfterTenSeconds() {
        Rig r;
        DisplayPage *p = r.ctx->display();
        QCOMPARE(p->state(), QStringLiteral("ready"));
        DisplayController *c = p->controller();
        QVariantMap out = c->outputs().first().toMap();
        const QString name = out["name"].toString();
        const QString before = out["modeText"].toString();
        int target = 0;
        for (const QVariant &v : out["rates"].toList())
            if (!v.toMap()["current"].toBool()) { target = v.toMap()["mHz"].toInt(); break; }
        QVERIFY2(target > 0, "the fixture offers another refresh rate");
        QVERIFY(c->setRefresh(name, target));
        QVERIFY(c->trialActive());
        QCOMPARE(c->trialSecondsLeft(), DisplayController::kConfirmSeconds);
        r.now += 4000;
        c->poll();
        QVERIFY(c->trialActive());
        QCOMPARE(c->trialSecondsLeft(), 6);
        r.now += 7000;
        c->poll();                                        // nobody pressed Keep
        QVERIFY(!c->trialActive());
        QCOMPARE(c->outputs().first().toMap()["modeText"].toString(), before);
    }
    void displayKeepSavesTheMode() {
        Rig r;
        DisplayController *c = r.ctx->display()->controller();
        const QVariantMap out = c->outputs().first().toMap();
        int target = 0;
        for (const QVariant &v : out["rates"].toList())
            if (!v.toMap()["current"].toBool()) { target = v.toMap()["mHz"].toInt(); break; }
        QVERIFY(c->setRefresh(out["name"].toString(), target));
        c->confirm();
        QVERIFY(!c->trialActive());
        QVERIFY(!c->outputs().first().toMap()["modeText"].toString().isEmpty());
        QVERIFY(QFileInfo::exists(r.path("config/taos/sway.d/20-display.conf")));
        // scale applies at once and is saved
        QVERIFY(c->setScale(out["name"].toString(), 1.5));
        QCOMPARE(c->outputs().first().toMap()["scalePercent"].toInt(), 150);
    }
    // The desktop and the phone run KWin: the page reads KScreen's answer and never starts swaymsg.
    void displayReadsTheScreensOnKWin() {
        Rig r;
        const auto script = [&](const QString &name, const QByteArray &body) {
            writeText(r.path(name), "#!/bin/sh\n" + body);
            QFile::setPermissions(r.path(name), QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        };
        script(QStringLiteral("kscreen"), R"(cat <<'J'
{"outputs":[{"connected":true,"currentModeId":"10","enabled":true,"id":1,"name":"HDMI-A-1","pos":{"x":0,"y":0},
"preferredModes":["1"],"rotation":1,"scale":1,"size":{"height":1200,"width":3840},"sizeMM":{"height":329,"width":1053},"type":6,
"modes":[{"id":"1","refreshRate":59.999000549316406,"size":{"height":1200,"width":3840}},
{"id":"10","refreshRate":119.99800109863281,"size":{"height":1200,"width":3840}}]}]}
J
)");
        script(QStringLiteral("swaymsg"), "touch \"" + r.path("swaymsg-ran").toUtf8() + "\"\n");
        qputenv("TAOS_SWAYMSG", r.path("swaymsg").toUtf8());
        const auto tidy = qScopeGuard([] { qunsetenv("TAOS_SWAYMSG"); });
        KScreenRunner kwin(r.path("kscreen"));
        DisplayPage p(&kwin, DisplayConfigFile(r.path("kwin.conf")), r.path("no-drm"), {}, true);
        QCOMPARE(p.state(), QStringLiteral("ready"));
        const QVariantMap screen = p.controller()->outputs().first().toMap();
        QCOMPARE(screen["label"].toString(), QStringLiteral("HDMI-A-1"));
        QCOMPARE(screen["nativeText"].toString(), QStringLiteral("3840 x 1200"));
        QCOMPARE(screen["rates"].toList().size(), 2);
        QTest::qWait(300);
        QVERIFY(!QFileInfo::exists(r.path("swaymsg-ran")));
    }
    void displayWithoutACompositorSaysSo() {
        Rig r;
        r.sway.failReads = true;
        r.ctx->display()->reload();
        QCOMPARE(r.ctx->display()->state(), QStringLiteral("error"));
        QVERIFY(!r.ctx->display()->message().isEmpty());
        r.sway.failReads = false;
        r.ctx->display()->reload();
        QCOMPARE(r.ctx->display()->state(), QStringLiteral("ready"));
    }

    // ---- sound (the bar's audio model on a fake sound server) ---------------------------------
    void soundControlsReachTheBackend() {
        Rig r;
        Audio *a = r.ctx->audio();
        QVERIFY(a->available());
        QVERIFY(a->hasOutput());
        QVERIFY(a->hasInput());
        const int active = r.ctx->activeRow(a->outputs());
        QVERIFY(active >= 0);
        QCOMPARE(a->outputs()->rows().at(active).title, QStringLiteral("Speakers"));
        a->setPercent(35);
        QCOMPARE(r.audio.st.sinks[0].volume, 35);
        a->setMuted(true);
        QVERIFY(r.audio.st.sinks[0].mute);
        a->setInputMuted(true);
        QVERIFY(r.audio.st.sources[0].mute);
        a->selectOutput(a->outputs()->rows().at(1 - active).id);
        QCOMPARE(r.audio.st.defaultSink, QStringLiteral("b"));
        QCOMPARE(a->outputs()->rows().at(r.ctx->activeRow(a->outputs())).title, QStringLiteral("Headphones"));
    }

    // ---- about -------------------------------------------------------------------------------
    void aboutReadsTheSystem() {
        Rig r;
        writeText(r.path("root/etc/hostname"), "orange-desk\n");
        writeText(r.path("root/etc/os-release"), "NAME=\"Debian GNU/Linux\"\nPRETTY_NAME=\"Debian GNU/Linux 13 (trixie)\"\n");
        writeText(r.path("root/proc/cpuinfo"), "processor\t: 0\nmodel name\t: Fake Core 9\nprocessor\t: 1\nmodel name\t: Fake Core 9\n");
        writeText(r.path("root/proc/meminfo"), "MemTotal:       16384000 kB\nMemFree: 1 kB\n");
        r.ctx->about()->refresh();
        QCOMPARE(r.ctx->about()->deviceName(), QStringLiteral("orange-desk"));
        QCOMPARE(r.ctx->about()->osName(), QStringLiteral("Debian GNU/Linux 13 (trixie)"));
        QString joined;
        for (const QVariant &v : r.ctx->about()->rows()) joined += v.toMap()["label"].toString() + "=" + v.toMap()["value"].toString() + ";";
        QVERIFY2(joined.contains("Fake Core 9, 2 cores"), qPrintable(joined));
        QVERIFY2(joined.contains("17 GB") || joined.contains("16 GB"), qPrintable(joined));
        QVERIFY2(joined.contains("Storage="), qPrintable(joined));
    }

    // ---- wallpaper chooser, search and deep link ----------------------------------------------
    void wallpaperSearchDeepLinkAndChoice() {
        Rig r;
        const QString wpDir = r.path("wallpapers");
        QDir().mkpath(wpDir + QStringLiteral("/neural"));
        QDir().mkpath(wpDir + QStringLiteral("/fjord"));
        writeText(wpDir + QStringLiteral("/neural/dark-3840x2160.jpg"), "jpg");
        writeText(wpDir + QStringLiteral("/fjord/dark-3840x2160.jpg"), "jpg");
        writeText(wpDir + QStringLiteral("/index.json"),
                  "{\"default\":\"neural\",\"wallpapers\":["
                  "{\"id\":\"neural\",\"title\":\"Neural\",\"default\":true,\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"neural/dark-3840x2160.jpg\"}}},"
                  "{\"id\":\"fjord\",\"title\":\"Fjord\",\"default\":false,\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"fjord/dark-3840x2160.jpg\"}}}"
                  "]}");
        qputenv("TAOS_WALLPAPER_DIR", wpDir.toUtf8());

        // Search finds appearance.wallpaper by title and keyword.
        const QVariantList hits = r.ctx->catalog()->search(QStringLiteral("wallpaper"));
        bool found = false;
        for (const QVariant &v : hits) {
            if (v.toMap()["id"].toString() == QStringLiteral("appearance.wallpaper")) found = true;
        }
        QVERIFY(found);

        // Deep link --setting appearance.wallpaper opens Appearance and focuses appearance.wallpaper.
        Navigator nav(r.ctx->catalog());
        QVERIFY(nav.applyArguments({QStringLiteral("--setting"), QStringLiteral("appearance.wallpaper")}));
        QCOMPARE(nav.section(), QStringLiteral("appearance"));
        QCOMPARE(nav.setting(), QStringLiteral("appearance.wallpaper"));

        qunsetenv("TAOS_WALLPAPER_DIR");
    }

    // One tile per picture; the version without the taOS name is a choice beside it and stays chosen on the next picture.
    void wallpaperWithAndWithoutTheName() {
        QTemporaryDir tmp;
        const QString dir = tmp.path();
        QByteArray list;
        for (const QByteArray &id : {QByteArray("neural"), QByteArray("dune"), QByteArray("fjord")}) {
            for (const QByteArray &v : {id, QByteArray(id + "-plain")}) {
                QDir().mkpath(dir + QLatin1Char('/') + QString::fromLatin1(v));
                writeText(dir + QLatin1Char('/') + QString::fromLatin1(v) + QStringLiteral("/dark-3840x2160.jpg"), "picture");
                list += "{\"id\":\"" + v + "\",\"title\":\"" + v + "\"," + (v == id ? QByteArray() : "\"plainOf\":\"" + id + "\",")
                        + "\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"" + v + "/dark-3840x2160.jpg\"}}},";
            }
        }
        list += "{\"id\":\"single\",\"title\":\"single\",\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"neural/dark-3840x2160.jpg\"}}}";
        writeText(dir + QStringLiteral("/index.json"), "{\"default\":\"neural\",\"wallpapers\":[" + list + "]}");
        qputenv("TAOS_WALLPAPER_DIR", dir.toUtf8());
        Rig rig;
        auto *t = rig.ctx->themes();
        const auto shown = [&] {
            QStringList out;
            for (const QVariant &v : t->wallpapers()) {
                const QVariantMap m = v.toMap();
                out << m["picture"].toString() + QLatin1Char('=') + m["id"].toString() + (m["current"].toBool() ? QStringLiteral("*") : QString());
            }
            return out;
        };
        QVERIFY(t->wallpaperNamed());
        QVERIFY(t->wallpaperNameChoice());
        QCOMPARE(shown(), (QStringList{"neural=neural", "dune=dune", "fjord=fjord", "single=single"}));

        QVERIFY(t->setWallpaper(QStringLiteral("dune")));
        QVERIFY(t->setWallpaperNamed(false));
        QCOMPARE(t->wallpaperChoice(), QStringLiteral("dune-plain"));
        QVERIFY(!t->wallpaperNamed());
        QCOMPARE(shown(), (QStringList{"neural=neural-plain", "dune=dune-plain*", "fjord=fjord-plain", "single=single"}));

        QVERIFY(t->setWallpaperNamed(true));
        QCOMPARE(t->wallpaperChoice(), QStringLiteral("dune"));

        QVERIFY(t->setWallpaper(QStringLiteral("theme")));   // following the theme: its picture without the name
        QVERIFY(t->setWallpaperNamed(false));
        QCOMPARE(t->wallpaperChoice(), QStringLiteral("neural-plain"));

        QVERIFY(t->setWallpaper(QStringLiteral("single")));
        QVERIFY(!t->wallpaperNameChoice());
        QVERIFY(!t->setWallpaperNamed(false));
        QCOMPARE(t->wallpaperChoice(), QStringLiteral("single"));
    }

    void wallpaperChooserQmlRolesKeyboardAndPhoneWidths() {
        QTemporaryDir wpTmp;
        QVERIFY(wpTmp.isValid());
        const QString wpDir = wpTmp.path();
        for (const QString &id : {QStringLiteral("neural"), QStringLiteral("fjord"), QStringLiteral("dune")}) {
            QDir().mkpath(wpDir + QLatin1Char('/') + id);
            QImage img(16, 9, QImage::Format_RGB32);
            img.fill(id == QLatin1String("fjord") ? QColor(30, 80, 120) : QColor(40, 45, 55));
            QVERIFY(img.save(wpDir + QLatin1Char('/') + id + QStringLiteral("/dark-3840x2160.jpg"), "JPEG"));
        }
        writeText(wpDir + QStringLiteral("/index.json"),
                  "{\"default\":\"neural\",\"wallpapers\":["
                  "{\"id\":\"neural\",\"title\":\"Neural\",\"default\":true,\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"neural/dark-3840x2160.jpg\"}}},"
                  "{\"id\":\"fjord\",\"title\":\"Fjord\",\"default\":false,\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"fjord/dark-3840x2160.jpg\"}}},"
                  "{\"id\":\"dune\",\"title\":\"Dune\",\"default\":false,\"variants\":[\"dark\"],\"files\":{\"dark\":{\"3840x2160\":\"dune/dark-3840x2160.jpg\"}}}"
                  "]}");
        qputenv("TAOS_WALLPAPER_DIR", wpDir.toUtf8());

        Rig rig;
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
        QVERIFY(!engine.rootObjects().isEmpty());
        auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
        QVERIFY(w != nullptr);
        w->resize(900, 720);
        w->show();
        QVERIFY(QTest::qWaitForWindowExposed(w));
        rig.ctx->nav()->navigate(QStringLiteral("appearance"), QStringLiteral("appearance.wallpaper"));

        std::function<QQuickItem *(QQuickItem *, const QString &)> findByName = [&](QQuickItem *root, const QString &name) -> QQuickItem * {
            if (!root) return nullptr;
            if (root->objectName() == name) return root;
            for (QQuickItem *c : root->childItems())
                if (QQuickItem *found = findByName(c, name)) return found;
            return nullptr;
        };

        QQuickItem *flow = nullptr;
        QTRY_VERIFY_WITH_TIMEOUT((flow = findByName(w->contentItem(), QStringLiteral("wallpaper-flow"))) != nullptr, 3000);
        QQuickItem *follow = findByName(flow, QStringLiteral("wallpaper-tile-theme"));
        QQuickItem *neural = findByName(flow, QStringLiteral("wallpaper-tile-neural"));
        QQuickItem *fjord = findByName(flow, QStringLiteral("wallpaper-tile-fjord"));
        QQuickItem *dune = findByName(flow, QStringLiteral("wallpaper-tile-dune"));
        QVERIFY(follow && neural && fjord && dune);

        // "Follow theme" is the first tile and has RadioButton accessible role.
        QCOMPARE(follow->x(), 0.0);
        QCOMPARE(follow->y(), 0.0);
        QVERIFY(neural->x() > follow->x() || neural->y() > follow->y());
        auto *accFollow = QAccessible::queryAccessibleInterface(follow);
        auto *accFjord = QAccessible::queryAccessibleInterface(fjord);
        QVERIFY(accFollow && accFjord);
        QCOMPARE(accFollow->role(), QAccessible::RadioButton);
        QCOMPARE(accFjord->role(), QAccessible::RadioButton);
        QCOMPARE(accFollow->state().checked, true);

        // Keyboard choice (Return) on Fjord updates the wallpaper choice immediately.
        fjord->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Return);
        QTRY_COMPARE_WITH_TIMEOUT(rig.ctx->themes()->wallpaperChoice(), QStringLiteral("fjord"), 2000);
        // Repeater recreates delegates when the model list changes; re-resolve items before inspecting.
        neural = findByName(flow, QStringLiteral("wallpaper-tile-neural"));
        fjord = findByName(flow, QStringLiteral("wallpaper-tile-fjord"));
        dune = findByName(flow, QStringLiteral("wallpaper-tile-dune"));
        QVERIFY(neural && fjord && dune);
        accFjord = QAccessible::queryAccessibleInterface(fjord);
        accFollow = QAccessible::queryAccessibleInterface(follow);
        QVERIFY(accFjord && accFollow);
        QCOMPARE(accFjord->state().checked, true);
        QCOMPARE(accFollow->state().checked, false);

        const QString shotDir = qEnvironmentVariable("TAOS_SETTINGS_SHOT_DIR");
        if (!shotDir.isEmpty()) {
            QDir().mkpath(shotDir);
            QTest::qWait(80);
            w->grabWindow().save(shotDir + QStringLiteral("/appearance-dark-wide.png"));
            rig.ctx->themes()->setMode(QStringLiteral("light"));
            QTest::qWait(120);
            w->grabWindow().save(shotDir + QStringLiteral("/appearance-light-wide.png"));
            rig.ctx->themes()->setMode(QStringLiteral("dark"));
            QTest::qWait(80);
        }

        // Phone widths 360 and 412: two tiles per row and nothing cut off.
        for (int phoneW : {360, 412}) {
            w->resize(phoneW, 720);
            QTest::qWait(120);
            if (!shotDir.isEmpty()) {
                w->grabWindow().save(shotDir + QStringLiteral("/appearance-dark-phone-%1.png").arg(phoneW));
            }
            QVERIFY2(flow->width() > 0 && flow->width() <= phoneW, qPrintable(QString::number(flow->width())));
            // First row has Follow theme + Neural; second row starts with Fjord.
            QCOMPARE(follow->y(), neural->y());
            QVERIFY2(fjord->y() > follow->y(), qPrintable(QStringLiteral("phoneW=%1 fjord.y=%2 follow.y=%3").arg(phoneW).arg(fjord->y()).arg(follow->y())));
            QCOMPARE(fjord->y(), dune->y());
            for (QQuickItem *tile : {follow, neural, fjord, dune}) {
                QVERIFY2(tile->x() >= 0.0 && tile->x() + tile->width() <= flow->width() + 0.5,
                         qPrintable(QStringLiteral("phoneW=%1 tile=%2 x=%3 w=%4 flowW=%5")
                                        .arg(phoneW).arg(tile->objectName()).arg(tile->x()).arg(tile->width()).arg(flow->width())));
                QVERIFY(tile->width() >= 100.0);
            }
        }

        qunsetenv("TAOS_WALLPAPER_DIR");
    }
};

QTEST_MAIN(TestSettings)
#include "tst_settings.moc"

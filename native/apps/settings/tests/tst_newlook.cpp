// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings in the new look: the sections and their groups, the keys, every setting on its page, the previews of the
// appearance page, the old controls gone and no QML warning anywhere. Fake engines and temporary folders (rig.h).
#include <QFile>
#include <QImage>
#include <QQmlApplicationEngine>
#include <QQmlError>
#include <QtQml/qqml.h>

#include "apphost.h"
#include "rig.h"
#include "storeengine.h"

using namespace Qt::StringLiterals;

static QStringList g_warnings;
static QtMessageHandler g_before = nullptr;
static void collect(QtMsgType type, const QMessageLogContext &ctx, const QString &text)
{
    const bool qml = text.contains(u".qml"_s) || QByteArray(ctx.category).startsWith("qml") || QByteArray(ctx.category) == "js";
    if ((type == QtWarningMsg || type == QtCriticalMsg) && qml)
        g_warnings << text;
    g_before(type, ctx, text);
}

static const QStringList kOrder{u"appearance"_s, u"display"_s, u"dock"_s, u"desktop"_s, u"lock"_s, u"notifications"_s, u"sound"_s,
                                u"network"_s, u"controller"_s, u"apps"_s, u"defaultapps"_s, u"gpu"_s, u"updates"_s, u"about"_s};

class TstNewLook : public QObject
{
    Q_OBJECT
    QTemporaryDir m_wallpapers;
    std::unique_ptr<Rig> m_rig;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;

    QQuickItem *named(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
    }
    QQuickItem *page(const QString &id)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->isVisible() && i->property("sectionId").toString() == id; });
    }
    void open(const QString &section, const QString &setting = QString())
    {
        QVERIFY2(m_rig->ctx->nav()->navigate(section, setting), qPrintable(section + u' ' + setting));
        m_win->setProperty("inDetail", true);
        QTest::qWait(120);
    }
    void wallpaper(const QString &id, const QColor &dark, const QColor &light)
    {
        const QString d = m_wallpapers.path() + u'/' + id;
        QDir().mkpath(d);
        for (const auto &v : {qMakePair(u"dark"_s, dark), qMakePair(u"light"_s, light)}) {
            QImage img(160, 90, QImage::Format_RGB32);
            img.fill(v.second);
            QVERIFY(img.save(d + u'/' + v.first + u"-3840x2160.jpg"_s, "JPEG"));
        }
    }

private Q_SLOTS:
    void initTestCase()
    {
        wallpaper(u"neural"_s, QColor(20, 24, 40), QColor(220, 224, 240));
        wallpaper(u"fjord"_s, QColor(10, 60, 50), QColor(200, 240, 230));
        QByteArray index = "{\"default\":\"neural\",\"wallpapers\":[";
        for (const char *id : {"neural", "fjord"}) {
            index += QByteArray("{\"id\":\"") + id + "\",\"title\":\"" + id + "\",\"variants\":[\"dark\",\"light\"],\"files\":{"
                     "\"dark\":{\"3840x2160\":\"" + id + "/dark-3840x2160.jpg\"},\"light\":{\"3840x2160\":\"" + id + "/light-3840x2160.jpg\"}}},";
        }
        index.chop(1);
        index += "]}";
        QFile f(m_wallpapers.path() + u"/index.json"_s);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(index);
        f.close();
        qputenv("TAOS_WALLPAPER_DIR", m_wallpapers.path().toUtf8());

        m_rig = std::make_unique<Rig>(u"two.json"_s);
        m_session = std::make_unique<Taos::Session>(Taos::ClientOptions());
        Taos::registerQmlTypes();
        Taos::Store::registerStoreQmlTypes();
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.settings"_s);
        m_context->setStyle(m_rig->ctx->style());
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", m_context.get());
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", m_rig->ctx);
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        connect(m_engine.get(), &QQmlEngine::warnings, this, [](const QList<QQmlError> &list) {
            for (const QQmlError &e : list)
                g_warnings << e.toString();
        });
        g_before = qInstallMessageHandler(collect);
        m_engine->load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->resize(1240, 800);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        QTest::qWait(300);
    }
    void cleanupTestCase()
    {
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_rig.reset();
        qInstallMessageHandler(g_before);
    }

    void sections_are_in_their_groups()
    {
        QStringList ids, groups;
        for (const QVariant &v : m_rig->ctx->catalog()->sections()) {
            ids << v.toMap().value(u"id"_s).toString();
            groups << v.toMap().value(u"groupTitle"_s).toString();
        }
        QCOMPARE(ids, kOrder);
        const QStringList want = QStringList(5, u"This desktop"_s) + QStringList(2, u"Alerts"_s) + QStringList(2, u"Connections"_s)
                                 + QStringList(5, u"This computer"_s);
        QCOMPARE(groups, want);
        open(u"appearance"_s);
        for (const QString &title : {u"This desktop"_s, u"Alerts"_s, u"Connections"_s, u"This computer"_s})
            QVERIFY2(findItem(m_win->contentItem(), [&](QQuickItem *i) {
                         return i->isVisible() && i->inherits("QQuickText") && i->property("text").toString() == title;
                     }), qPrintable(title));
    }

    void arrow_keys_skip_the_headers()
    {
        open(u"appearance"_s);
        QQuickItem *list = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->inherits("QQuickListView") && i->property("count").toInt() == kOrder.size();
        });
        QVERIFY2(list, "no list of the sections");
        list->forceActiveFocus();
        QStringList seen{m_rig->ctx->nav()->section()};
        for (int i = 1; i < kOrder.size(); ++i) {
            QTest::keyClick(m_win, Qt::Key_Down);
            seen << m_rig->ctx->nav()->section();
        }
        QCOMPARE(seen, kOrder);
        for (int i = kOrder.size() - 2; i >= 0; --i) {
            QTest::keyClick(m_win, Qt::Key_Up);
            QCOMPARE(m_rig->ctx->nav()->section(), kOrder.at(i));
        }
    }

    void every_section_id_still_opens()
    {
        for (const QString &id : kOrder) {
            QVERIFY2(m_rig->ctx->nav()->applyArguments({u"--section"_s, id}), qPrintable(id));
            m_win->setProperty("inDetail", true);
            QTRY_VERIFY2(page(id), qPrintable(id));
        }
    }

    void every_setting_of_the_catalogue_is_found_on_its_page()
    {
        // the plugins group shows when a plugin is installed
        const QString pkg = m_rig->path(u"pkgs/org.example.demo"_s);
        QDir().mkpath(pkg + u"/bin"_s);
        QFile engine(pkg + u"/bin/engine"_s);
        QVERIFY(engine.open(QIODevice::WriteOnly));
        engine.write("#!/bin/sh\nexit 0\n");
        engine.close();
        engine.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        QFile manifest(pkg + u"/manifest.json"_s);
        QVERIFY(manifest.open(QIODevice::WriteOnly));
        manifest.write(R"({"schemaVersion":1,"id":"org.example.demo","name":"Demo","version":"1.0","taos_api":"1.0",
                         "signature":"local","extends":["settings.panel"],"engine":{"exec":"bin/engine"},"actions":{"setOn":"b"},
                         "settings.panel":{"title":"Demo","page":"network","section":[{"type":"toggle","title":"On","bind":"on","action":"setOn"}]}})");
        manifest.close();
        QString why;
        QVERIFY2(m_rig->ctx->plugins()->registry()->install(pkg, &why), qPrintable(why));
        m_rig->ctx->plugins()->registry()->reload();

        QStringList missing;
        for (const TaosSettings::SettingEntry &s : m_rig->ctx->catalog()->settingList()) {
            open(s.section, s.id);
            QQuickItem *p = page(s.section);
            QVERIFY2(p, qPrintable(s.section));
            if (!findItem(p, [&](QQuickItem *i) { return i->property("settingId").toString() == s.id; }))
                missing << s.id;
        }
        QVERIFY2(missing.isEmpty(), qPrintable(missing.join(u", "_s)));
    }

    void every_page_is_titled_as_the_list_names_it()
    {
        for (const QString &id : kOrder) {
            open(id);
            QQuickItem *p = page(id);
            QVERIFY2(p, qPrintable(id));
            QCOMPARE(p->property("title").toString(), m_rig->ctx->catalog()->sectionTitle(id));
        }
    }

    // Inter is the taOS face: no words on any page ask for another one.
    void every_word_asks_for_inter()
    {
        QStringList other;
        for (const QString &id : kOrder) {
            open(id);
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                // what is painted: a control's own font is drawn only through its text item
                if (i->isVisible() && (i->inherits("QQuickText") || i->inherits("QQuickTextInput")) && !i->property("text").toString().isEmpty()) {
                    const QString family = i->property("font").value<QFont>().family();
                    if (family != u"Inter"_s)
                        other << id + u": "_s + i->property("text").toString() + u" ("_s + family + u')';
                }
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(m_win->contentItem());
        }
        other.removeDuplicates();
        QVERIFY2(other.isEmpty(), qPrintable(other.join(u'\n')));
    }

    // A plugin's panel: "Charging" stays above the next row, and the choices never crowd each other.
    void the_plugin_panel_fits()
    {
        const QString pkg = m_rig->path(u"pkgs/org.example.pods"_s);
        QDir().mkpath(pkg + u"/bin"_s);
        QFile engine(pkg + u"/bin/engine"_s);
        QVERIFY(engine.open(QIODevice::WriteOnly));
        engine.write("#!/bin/sh\nexit 0\n");
        engine.close();
        engine.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        QFile manifest(pkg + u"/manifest.json"_s);
        QVERIFY(manifest.open(QIODevice::WriteOnly));
        manifest.write(R"({"schemaVersion":1,"id":"org.example.pods","name":"Pods","version":"1.0","taos_api":"1.0",
            "signature":"local","extends":["settings.panel"],"engine":{"exec":"bin/engine"},"actions":{"setMode":"s"},
            "settings.panel":{"title":"Pods","page":"network","section":[
              {"type":"battery","cells":[{"label":"Case","level":"case","charging":"caseCharging"}]},
              {"type":"segmented","label":"Noise control","options":"modes","current":"mode","action":"setMode",
               "labels":{"off":{"label":"Off"},"anc":{"label":"Noise cancellation"},"transparency":{"label":"Transparency"},
                         "adaptive":{"label":"Adaptive"}}}]}})");
        manifest.close();
        QString why;
        QVERIFY2(m_rig->ctx->plugins()->registry()->install(pkg, &why), qPrintable(why));
        m_rig->ctx->plugins()->registry()->reload();
        PluginFace *pods = nullptr;
        for (PluginFace *f : m_rig->ctx->plugins()->faces())
            if (f->property("settingsTitle").toString() == u"Pods"_s)
                pods = f;
        QVERIFY(pods);
        pods->applyState({{u"present"_s, true}, {u"case"_s, 40}, {u"caseCharging"_s, true},
                          {u"modes"_s, QStringList{u"off"_s, u"anc"_s, u"transparency"_s, u"adaptive"_s}}, {u"mode"_s, u"anc"_s}});
        const QStringList labels{u"Off"_s, u"Noise cancellation"_s, u"Transparency"_s, u"Adaptive"_s};
        for (const int width : {390, 700, 1240}) {
            m_win->resize(width, 800);
            open(u"network"_s);
            QTest::qWait(300);
            QQuickItem *p = page(u"network"_s);
            QVERIFY(p);
            const auto in = [](QQuickItem *root, const QString &text) {
                return findItem(root, [&](QQuickItem *i) { return i->isVisible() && i->inherits("QQuickText") && i->property("text").toString() == text; });
            };
            QQuickItem *charging = in(p, u"Charging"_s);
            QQuickItem *next = named(u"pluginSegmented"_s);
            QVERIFY(charging && next);
            QVERIFY2(charging->mapToScene(QPointF(0, charging->height())).y() <= next->mapToScene(QPointF(0, 0)).y(),
                     qPrintable(u"Charging runs under the next row at %1"_s.arg(width)));
            QQuickItem *seg = named(u"pluginSegmentedControl"_s);
            if (seg && seg->isVisible()) {
                qreal right = -1e9;
                for (const QString &label : labels) {
                    QQuickItem *t = in(seg, label);
                    QVERIFY2(t, qPrintable(label));
                    const qreal painted = t->property("contentWidth").toReal();
                    const QString at = label + u" at "_s + QString::number(width);
                    QVERIFY2(t->property("lineCount").toInt() == 1 && painted <= t->width() + 0.5 && !t->property("truncated").toBool(), qPrintable(at));
                    const qreal left = t->mapToScene(QPointF((t->width() - painted) / 2, 0)).x();
                    QVERIFY2(left >= right + 6, qPrintable(at + u" touches the one before"_s));
                    right = left + painted;
                }
            } else {
                QQuickItem *pick = named(u"pluginSegmentedPicker"_s);
                QVERIFY2(pick && pick->isVisible(), qPrintable(QString::number(width)));
                QCOMPARE(pick->property("displayText").toString(), u"Noise cancellation"_s);
                QVERIFY(in(pick, u"Noise cancellation"_s) && !in(pick, u"Noise cancellation"_s)->property("truncated").toBool());
            }
        }
        m_win->resize(1240, 800);
        open(u"network"_s);
        QVERIFY(named(u"pluginSegmentedControl"_s)->isVisible());   // where the words fit, it stays a segmented control
    }

    // The switch no longer moves itself, so an accepted change has to bring it round: every one that can be used.
    void an_accepted_change_moves_every_switch()
    {
        m_win->resize(1240, 800);
        QStringList tried;
        for (const QString &id : {u"dock"_s, u"notifications"_s, u"sound"_s, u"apps"_s}) {
            open(id);
            QTest::qWait(200);
            QQuickItem *p = page(id);
            QVERIFY(p);
            QStringList labels;
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (i->isVisible() && i->isEnabled() && i->metaObject()->indexOfSignal("flipped(bool)") >= 0)
                    labels << i->property("label").toString();
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(p);
            for (const QString &label : std::as_const(labels)) {
                const auto find = [&] {
                    return findItem(page(id), [&](QQuickItem *i) { return i->isVisible() && i->metaObject()->indexOfSignal("flipped(bool)") >= 0
                                                                          && i->property("label").toString() == label; });
                };
                for (int round = 0; round < 2; ++round) {   // there and back
                    QQuickItem *sw = find();
                    QVERIFY2(sw, qPrintable(id + u' ' + label));
                    const bool was = sw->property("checked").toBool();
                    sw->forceActiveFocus();
                    QTest::keyClick(m_win, Qt::Key_Space);
                    QVERIFY2(QTest::qWaitFor([&] { return find() && find()->property("checked").toBool() != was; }, 3000),
                             qPrintable(id + u": "_s + label + u" did not move"_s));
                }
                tried << id + u": "_s + label;
            }
        }
        qInfo().noquote() << "switches moved:" << tried.join(u"; "_s);
        QVERIFY(tried.size() >= 8);
    }

    void the_theme_previews_follow_the_wallpaper()
    {
        open(u"appearance"_s);
        const auto shows = [&](const QString &mode, const QString &property) {
            QQuickItem *p = named(u"modePreview-"_s + mode);
            return p ? p->property(property.toUtf8().constData()).toString() : QString();
        };
        for (const QString &id : {u"neural"_s, u"fjord"_s}) {
            QVERIFY(m_rig->ctx->themes()->setWallpaper(id));
            QTRY_VERIFY2(shows(u"dark"_s, u"darkWallpaper"_s).endsWith(id + u"/dark-3840x2160.jpg"_s), qPrintable(id));
            QVERIFY2(shows(u"light"_s, u"lightWallpaper"_s).endsWith(id + u"/light-3840x2160.jpg"_s), qPrintable(id));
            QVERIFY(shows(u"auto"_s, u"darkWallpaper"_s).endsWith(id + u"/dark-3840x2160.jpg"_s));
            QVERIFY(shows(u"auto"_s, u"lightWallpaper"_s).endsWith(id + u"/light-3840x2160.jpg"_s));
        }
        // the colours come from the tokens of each variant, whatever is showing now
        QVERIFY(m_rig->ctx->themes()->setMode(u"light"_s));
        const QString ground = shows(u"dark"_s, u"darkGround"_s);
        QVERIFY(!ground.isEmpty());
        QVERIFY(QColor(ground).lightnessF() < 0.5);
        QVERIFY(QColor(shows(u"light"_s, u"lightGround"_s)).lightnessF() > 0.5);
        QVERIFY(m_rig->ctx->themes()->setMode(u"dark"_s));
        QVERIFY(m_rig->ctx->themes()->setWallpaper(u"theme"_s));
    }

    void old_controls_are_gone()
    {
        QStringList left;
        for (const QString &name : {u"Btn"_s, u"Toggle"_s, u"Segmented"_s, u"Group"_s, u"SRow"_s, u"SBlock"_s, u"Txt"_s, u"Icon"_s,
                                    u"PageBase"_s, u"SliderCtl"_s})
            if (QFile::exists(u":/my.taos.settings/"_s + name + u".qml"_s))
                left << name;
        QVERIFY2(left.isEmpty(), qPrintable(left.join(u", "_s)));
    }

    void no_qml_warnings_on_any_page()
    {
        for (const QSize &size : {QSize(1240, 800), QSize(390, 844)}) {
            m_win->resize(size);
            for (const QString &mode : {u"dark"_s, u"light"_s}) {
                QVERIFY(m_rig->ctx->themes()->setMode(mode));
                for (const QString &id : kOrder)
                    open(id);
                m_win->setProperty("inDetail", false);
                QTest::qWait(150);
                m_rig->ctx->nav()->setQuery(u"zoom"_s);
                QTest::qWait(150);
                m_rig->ctx->nav()->setQuery(u"qqqzzz"_s);
                QTest::qWait(100);
                m_rig->ctx->nav()->setQuery(QString());
            }
        }
        m_win->resize(1240, 800);
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n')));
    }
};

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    TstNewLook test;
    return QTest::qExec(&test, argc, argv);
}
#include "tst_newlook.moc"

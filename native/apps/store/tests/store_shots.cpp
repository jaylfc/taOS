// SPDX-License-Identifier: AGPL-3.0-or-later
// Pictures of every state of the Store, drawn offscreen with the Store's own saved catalogue and pictures, served by
// the fake controller. Not a test: shots.sh runs it. STORE_SHOTS_DIR is where the pictures go, STORE_SHOTS_SIZES the
// sizes ("1240x800,390x844"), TAOS_THEME_VARIANT and TAOS_PHONE_CHROME are read by the app as always.
#include <QCursor>
#include <QFontDatabase>
#include <QFontInfo>
#include <QTemporaryDir>

#include "apphost.h"
#include "glass.h"
#include "index_test_util.h"
#include "storeengine.h"
#include "taosqt/qmlapp.h"
#include "theme.h"
#include "thememanager.h"

using namespace Qt::StringLiterals;

namespace {
void writeFile(const QString &p, const QByteArray &d)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly));
    f.write(d);
}
QByteArray jq(const char *text) { return QByteArray(text).replace('\'', '"'); }

// AppHost with the person's theme loaded the way an app loads it (the tests draw with the built-in colours only).
class ShotHost
{
public:
    ShotHost(const QUrl &controller, const QString &user, const QString &password)
        : m_session(hostOptions(controller))
    {
        ThemeManager::Options o;
        o.pinnedTheme = qEnvironmentVariable("TAOS_THEME");
        o.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
        o.watch = false;
        m_themes = std::make_unique<ThemeManager>(&m_theme, o);
        QString err;
        if (!m_themes->start(&err))
            qWarning().noquote() << "theme not loaded:" << err;
        Taos::setDefaultClient(m_session.client());
        Taos::registerQmlTypes();
        qmlRegisterSingletonType<Taos::AppContext>("Taos", 1, 0, "Taos", [](QQmlEngine *, QJSEngine *) -> QObject * { return g_currentContext; });
        m_session.signIn(user, password);
    }
    ~ShotHost()
    {
        delete m_root;
        delete m_ctx;
        g_currentContext = nullptr;
    }
    bool waitSignedIn() { return waitFor([this] { return m_session.state() == Taos::Session::SignedIn; }, 15000); }
    QQuickWindow *load()
    {
        m_ctx = new Taos::AppContext(&m_session, u"my.taos.store"_s);
        QQmlEngine::setObjectOwnership(m_ctx, QQmlEngine::CppOwnership);
        m_ctx->setStyle(&m_style);
        g_currentContext = m_ctx;
        m_ctx->setEngine(&m_engine);
        m_engine.addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent comp(&m_engine, QUrl(u"qrc:/my.taos.store/Main.qml"_s));
        m_root = comp.create();
        auto *w = qobject_cast<QQuickWindow *>(m_root);
        if (!w) {
            qWarning().noquote() << "QML load failed:" << comp.errorString();
            return nullptr;
        }
        Taos::applyPhoneChrome(w);   // TAOS_PHONE_CHROME, exactly as an app started on the phone
        w->show();
        QTest::qWaitForWindowExposed(w);
        return w;
    }

private:
    Taos::Session m_session;
    Theme m_theme;
    Style m_style{&m_theme};
    std::unique_ptr<ThemeManager> m_themes;
    QQmlEngine m_engine;
    Taos::AppContext *m_ctx = nullptr;
    QObject *m_root = nullptr;
};
} // namespace

class StoreShots : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    ShotHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_home, m_groups;
    QString m_out, m_tag;
    QSize m_size;

    QObject *engine() { return m_win->property("engine").value<QObject *>(); }
    void click(const QString &accessible)
    {
        QQuickItem *b = findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->property("accessibleName").toString() == accessible && i->isVisible(); });
        if (!b) {
            qWarning().noquote() << "no button" << accessible << m_tag;
            return;
        }
        QMetaObject::invokeMethod(b, "clicked");
        QTest::qWait(250);
    }
    void open(const char *installedApps = "[]", const QJsonObject &control = {}, const QString &password = u"hunter2-secret-pw"_s, bool wait = true)
    {
        delete m_host;
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/taos"_s).removeRecursively();
        writeFile(m_groups.path() + u"/list.json"_s, QByteArray("{\"ok\":true,\"apps\":") + jq(installedApps) + "}");
        QJsonObject c{{u"store"_s, u"seed"_s}, {u"admin"_s, true}, {u"outcome"_s, QJsonObject()}, {u"install_delay_ms"_s, 0},
                      {u"catalog_fail"_s, 0}, {u"catalog_delay_ms"_s, 0}, {u"catalog_file"_s, QString::fromUtf8(SNAPSHOT_JSON)}};
        for (auto it = control.begin(); it != control.end(); ++it)
            c.insert(it.key(), it.value());
        m_fake->config(c);
        m_host = new ShotHost(m_fake->url(), u"alex"_s, password);
        if (password == u"hunter2-secret-pw"_s)
            QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load();
        QVERIFY(m_win);
        m_win->resize(m_size);
        // the offscreen pointer rests on the close button: its tooltip is not part of the picture
        QTest::mouseMove(m_win, QPoint(m_size.width() / 2, m_size.height() - 2));
        if (wait && password == u"hunter2-secret-pw"_s && !control.contains(u"catalog_fail"_s))
            QVERIFY(waitFor([this] { return engine() && engine()->property("loaded").toBool() && !engine()->property("loading").toBool(); }, 20000));
        QTest::qWait(wait ? 900 : 300);
    }
    void page(const QString &section, const QString &detail = {}, const QString &query = {})
    {
        m_win->setProperty("query", QString());
        m_win->setProperty("section", section);
        m_win->setProperty("detailId", detail);
        if (!query.isEmpty())
            m_win->setProperty("query", query);
        QTest::qWait(900);
    }
    // the offscreen pointer can rest on a window button: move it away and wait for the tooltip to close
    bool tooltipGone()
    {
        const auto tip = [this] {
            return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->property("text").toString().startsWith(u"Close  "_s); });
        };
        for (int n = 0; n < 6 && tip(); ++n) {
            const QPoint to(m_size.width() / 2 + n * 7, m_size.height() - 3 - n);
            QCursor::setPos(m_win->mapToGlobal(to));
            QTest::mouseMove(m_win, to);
            QTest::qWait(350);
        }
        return !tip();
    }
    void shot(const QString &name)
    {
        QTest::qWait(200);
        if (!tooltipGone())
            qWarning().noquote() << "tooltip still shown" << name << m_tag;
        // and the text that asks for it really is drawn in it (the window's title bar keeps the system's own font)
        const QList<QQuickItem *> words = findItems(m_win->contentItem(), [](QQuickItem *i) {
            return i->inherits("QQuickText") && i->isVisible() && i->property("font").value<QFont>().family() == u"Inter"_s;
        });
        QVERIFY2(!words.isEmpty(), "nothing on the screen asks for Inter");
        for (QQuickItem *w : words)
            QCOMPARE(QFontInfo(w->property("font").value<QFont>()).family(), u"Inter"_s);
        const QImage img = m_win->grabWindow();
        QVERIFY2(img.save(u"%1/%2-%3.png"_s.arg(m_out, name, m_tag)), qPrintable(name));
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_out = qEnvironmentVariable("STORE_SHOTS_DIR");
        QVERIFY2(!m_out.isEmpty(), "STORE_SHOTS_DIR");
        QDir().mkpath(m_out);
        // Inter, the taOS face, from STORE_SHOTS_FONT_DIR: only this tool loads it, the run has a home of its own
        const QDir fonts(qEnvironmentVariable("STORE_SHOTS_FONT_DIR"));
        for (const QString &f : fonts.entryList({u"Inter*.ttf"_s, u"Inter*.otf"_s}, QDir::Files))
            QFontDatabase::addApplicationFont(fonts.filePath(f));
        QVERIFY2(QFontInfo(QFont(u"Inter"_s)).family() == u"Inter"_s, "Inter is not loaded: set STORE_SHOTS_FONT_DIR");
        const QString r = m_home.path();
        qputenv("HOME", r.toUtf8());
        qputenv("XDG_DATA_HOME", (r + u"/data"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (r + u"/config"_s).toUtf8());
        qputenv("TAOS_WEBAPP_BROWSER", QByteArray(FAKE_BROWSER));
        qputenv("TAOS_WEBAPP_NO_NETWORK", "1");
        qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
        const QString d = m_groups.path();
        writeFile(d + u"/catalog.json"_s, jq("{'ok':true,'apps':[{'id':'desk-sample','name':'Sample','type':'container-desktop-app','description':'A sample desktop app','publisher':'Example','homepage':'https://x.example/','licence':'Sample Terms of Service','licence_url':'https://x.example/terms','licence_required':true,'terms_note':'Proprietary software of its publisher.','version':'apt','categories':['Development'],'can_update':true,'window_app_id':'desk-sample','grants':{}}]}"));
        writeFile(d + u"/groups.json"_s, jq("{'ok':true,'groups':[{'name':'default','display_name':'My apps','state':'running','apps':[]}]}"));
        qputenv("TAOS_APPGROUPS_BIN", QByteArray(FAKE_APPGROUPS));
        qputenv("FAKE_AG_DIR", d.toUtf8());
        Taos::Store::registerStoreQmlTypes();
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    // The programs of Flathub and Debian: a made-up catalogue, the real build program.
    void systemApps()
    {
        static const char *const names[][3] = {
            {"Paper Lantern", "Draw and paint with brushes that feel like paper", "Graphics"}, {"Tide Notes", "Notes that stay on your computer", "Office"},
            {"Night Train", "A quiet puzzle about timetables", "Game"}, {"Copper Wire", "Chat with people on your own network", "Network"},
            {"Slow Radio", "Listen to stations from everywhere and keep the ones you like best", "AudioVideo"}, {"Star Atlas", "Learn the night sky", "Education"}};
        IndexTest::Computer pc;
        QByteArray all;
        for (int n = 0; n < 600; ++n) {
            const auto &a = names[n % 6];
            const QByteArray no = n < 6 ? QByteArray() : " " + QByteArray::number(n / 6 + 1);
            all += IndexTest::component("org.example.App" + QByteArray::number(n), a[0] + no,
                                        QByteArray("<summary>") + a[1] + "</summary><description><p>" + a[1] + ". Made up for this picture.</p></description><project_license>GPL-3.0-or-later</project_license><categories><category>"
                                            + a[2] + "</category></categories><releases><release version=\"2." + QByteArray::number(n % 9) + "\"/></releases>");
        }
        IndexTest::write(pc.flathubFile(), IndexTest::catalogue(all));
        IndexTest::script(pc.dir.filePath(u"bin/flatpak"_s), "exit 1\n");
        qputenv("PATH", QFile::encodeName(pc.dir.filePath(u"bin"_s)) + ":" + qgetenv("PATH"));
        Taos::Store::SystemAppsModel::Places p;
        p.given = true;
        p.index = pc.index();
        p.stamp = pc.dir.filePath(u"cache/store/refreshed"_s);
        p.indexer = QStringLiteral(TAOS_STORE_INDEXER);
        p.flatpakRoots = QStringList{pc.flatpak()};
        Taos::Store::StoreEngine::useSystemApps(p);
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        for (const QString &s : qEnvironmentVariable("STORE_SHOTS_SIZES", u"1240x800"_s).split(u',')) {
            m_size = QSize(s.section(u'x', 0, 0).toInt(), s.section(u'x', 1).toInt());
            m_tag = variant + u'-' + s;
            open();
            QObject *sys = engine()->property("systemApps").value<QObject *>();
            QVERIFY(sys);
            page(u"apps"_s);
            QVERIFY(waitFor([&] { return sys->property("count").toInt() > 0; }, 20000));
            QQuickItem *list = nullptr;   // it comes after the Store's own rows
            QVERIFY(waitFor([&] {
                list = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"system-apps-apps"_s && i->isVisible(); });
                if (!list) for (QQuickItem *i : findItems(m_win->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->inherits("QQuickFlickable"); }))
                    if (i->property("contentHeight").toReal() > i->height()) i->setProperty("contentY", i->property("contentHeight").toReal() - i->height());
                return list != nullptr;
            }, 20000));
            QQuickItem *flick = list;
            while (flick && !flick->inherits("QQuickFlickable")) flick = flick->parentItem();
            QVERIFY(flick);
            flick->setProperty("contentY", list->mapToItem(flick->property("contentItem").value<QQuickItem *>(), QPointF()).y() - 220);
            shot(u"system-list"_s);
            QQuickItem *row = findItem(list, [](QQuickItem *i) { return i->objectName().startsWith(u"sysrow-"_s) && i->isVisible(); });
            QVERIFY(row);
            const QString first = row->objectName().mid(7);
            page(u"discover"_s, {}, u"lantern"_s);
            QVERIFY(waitFor([&] { return !sys->property("busy").toBool() && sys->property("count").toInt() > 0; }));
            shot(u"system-search"_s);
            page(u"apps"_s, first);
            QVERIFY(waitFor([&] { return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->property("text").toString().startsWith(u"Copper Wire"_s) && i->property("font").value<QFont>().pixelSize() > 18; }) != nullptr; }));
            shot(u"system-detail"_s);
        }
    }
    void pictures()
    {
        const char *installed = "[{'id':'desk-sample','name':'Sample','group':'default','installed_version':'1.0','licence_accepted':{'accepted_at':'2026-01-01T00:00:00Z'}}]";
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        const QStringList sizes = qEnvironmentVariable("STORE_SHOTS_SIZES", u"1240x800"_s).split(u',');
        for (const QString &s : sizes) {
            m_size = QSize(s.section(u'x', 0, 0).toInt(), s.section(u'x', 1).toInt());
            m_tag = variant + u'-' + s;
            open();
            page(u"discover"_s);
            shot(u"discover"_s);
            page(u"apps"_s);
            shot(u"section"_s);
            page(u"apps"_s, u"immich"_s);
            shot(u"app-free"_s);
            page(u"apps"_s, u"desk-sample"_s);
            click(u"Install Sample"_s);
            shot(u"app-licence"_s);
            page(u"discover"_s, {}, u"zzzzqq"_s);
            shot(u"search-none"_s);
            page(u"discover"_s, {}, u"note"_s);
            shot(u"search"_s);
            for (const char *sec : {"agents", "mcp", "plugins"}) {
                page(QString::fromLatin1(sec));
                shot(QString::fromLatin1(sec));
            }
            page(u"themes"_s);
            shot(u"themes"_s);
            open("[]", {{u"install_delay_ms"_s, 12000}});
            page(u"apps"_s, u"gitea"_s);
            click(u"Install Gitea"_s);
            shot(u"app-docker"_s);
            if (QQuickItem *yes = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"consentAccept"_s && i->isVisible(); }))
                QMetaObject::invokeMethod(yes, "clicked");
            const bool moving = waitFor([this] {
                QVariantMap st;
                QMetaObject::invokeMethod(engine(), "installState", Q_RETURN_ARG(QVariantMap, st), Q_ARG(QString, u"gitea"_s));
                return st.value(u"percent"_s).toDouble() > 0;
            }, 9000);
            if (!moving)
                qWarning().noquote() << "no percent while installing" << m_tag;
            shot(u"installing"_s);
            open(installed);
            QMetaObject::invokeMethod(engine(), "checkAppUpdate", Q_ARG(QString, u"desk-sample"_s));
            QTest::qWait(800);
            page(u"apps"_s, u"desk-sample"_s);
            shot(u"app-update"_s);
            page(u"installed"_s);
            shot(u"installed"_s);
            // loading and empty: no saved catalogue and no web apps behind the page
            const QString none = m_groups.path() + u"/none"_s;
            writeFile(none + u"/webapps.json"_s, "{}");
            writeFile(none + u"/entries.json"_s, "{\"entries\":[]}");
            qputenv("TAOS_STORE_CATALOG_DIR", none.toUtf8());
            qputenv("TAOS_STORE_WEBAPPS", (none + u"/webapps.json"_s).toUtf8());
            open("[]", {{u"catalog_delay_ms"_s, 4000}}, u"hunter2-secret-pw"_s, false);
            shot(u"loading"_s);
            QTest::qWait(4200);
            open("[]", {{u"catalog_file"_s, none + u"/entries.json"_s}});
            shot(u"empty"_s);
            qunsetenv("TAOS_STORE_CATALOG_DIR");
            qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
            open("[]", {{u"catalog_fail"_s, 403}});
            QTest::qWait(1200);
            shot(u"refused"_s);
            open("[]", {}, u"not-the-password"_s);
            QTest::qWait(1200);
            shot(u"signed-out"_s);
        }
        // the controller goes away: last, for there is no way back
        for (const QString &s : sizes) {
            m_size = QSize(s.section(u'x', 0, 0).toInt(), s.section(u'x', 1).toInt());
            m_tag = variant + u'-' + s;
            if (!m_fake)
                m_fake = new FakeHost;
            open();
            delete m_fake;
            m_fake = nullptr;
            QMetaObject::invokeMethod(engine(), "refresh");
            QTest::qWait(2500);
            shot(u"offline"_s);
        }
    }
};

QTEST_MAIN(StoreShots)
#include "store_shots.moc"

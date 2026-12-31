// SPDX-License-Identifier: AGPL-3.0-or-later
// Store, the new look: the line under a name, the Popular shelf, the hero, the facts of an app page, one Get button
// for every place, nothing cut at any width, the licence question before an install, and no QML warnings.
// The catalogue files of this test are its own (a folder named by TAOS_STORE_CATALOG_DIR); only the cover pictures
// are the Store's.
#include <QRegularExpression>
#include <QTemporaryDir>

#include "apphost.h"
#include "storeengine.h"

using namespace Qt::StringLiterals;

namespace {
QByteArray jq(const char *text) { return QByteArray(text).replace('\'', '"'); }
void writeFile(const QString &p, const QByteArray &d)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly));
    f.write(d);
}
QStringList g_warnings;
void keepWarnings(QtMsgType type, const QMessageLogContext &, const QString &message)
{
    if (type != QtDebugMsg && type != QtInfoMsg)
        g_warnings << message;
}
bool hasAncestorOfType(QQuickItem *i, const char *type)
{
    for (QQuickItem *p = i; p; p = p->parentItem())
        if (isType(p, type))
            return true;
    return false;
}
// a row that scrolls sideways on purpose (the section pills)
bool inSidewaysScroller(QQuickItem *i)
{
    for (QQuickItem *p = i->parentItem(); p; p = p->parentItem())
        if (p->inherits("QQuickFlickable") && p->property("contentWidth").toReal() > p->width() + 1)
            return true;
    return false;
}
} // namespace

class TstStoreLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_home, m_catalog, m_groups;

    QQuickItem *visibleByName(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QQuickItem *byAccessible(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->property("accessibleName").toString() == name && i->isVisible(); });
    }
    QObject *engine() { return m_win->property("engine").value<QObject *>(); }
    void click(QQuickItem *b)
    {
        QVERIFY(b);
        QMetaObject::invokeMethod(b, "clicked");
        QTest::qWait(150);
    }
    void page(const QString &section, const QString &detail = {}, const QString &query = {})
    {
        m_win->setProperty("query", QString());
        m_win->setProperty("section", section);
        m_win->setProperty("detailId", detail);
        if (!query.isEmpty())
            m_win->setProperty("query", query);
        QTest::qWait(500);
    }
    void open(const QJsonObject &patch = {}, const char *installedApps = "[]", const QString &profile = u"cpu-only"_s)
    {
        delete m_host;
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/taos"_s).removeRecursively();
        writeFile(m_groups.path() + u"/list.json"_s, QByteArray("{\"ok\":true,\"apps\":") + jq(installedApps) + "}");
        writeFile(m_groups.path() + u"/args.log"_s, {});
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, true}, {u"outcome"_s, QJsonObject()}, {u"install_delay_ms"_s, 0},
                        {u"catalog_fail"_s, 0}, {u"patch"_s, patch}, {u"profile"_s, profile}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.store"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.store/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(1240, 800);
        QVERIFY(waitFor([this] { return engine() && engine()->property("loaded").toBool() && !engine()->property("loading").toBool(); }));
        QTest::qWait(600);
    }
    // the ids of these rows of Discover, as they are read: top to bottom, left to right
    QStringList order(const QStringList &ids)
    {
        QList<QPair<QPointF, QString>> at;
        for (const QString &id : ids)
            if (QQuickItem *i = visibleByName(u"disc-"_s + id))
                at.append({i->mapToScene(QPointF()), id});
        std::sort(at.begin(), at.end(), [](const auto &a, const auto &b) {
            return qAbs(a.first.y() - b.first.y()) > 1 ? a.first.y() < b.first.y() : a.first.x() < b.first.x();
        });
        QStringList out;
        for (const auto &p : at)
            out << p.second;
        return out;
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_home.isValid() && m_catalog.isValid() && m_groups.isValid());
        const QString r = m_home.path();
        qputenv("HOME", r.toUtf8());
        qputenv("XDG_DATA_HOME", (r + u"/data"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (r + u"/config"_s).toUtf8());
        qputenv("TAOS_WEBAPP_BROWSER", QByteArray(FAKE_BROWSER));
        qputenv("TAOS_WEBAPP_NO_NETWORK", "1");
        qputenv("FAKE_BROWSER_STOP", (r + u"/stop"_s).toUtf8());
        qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
        // the Store looks for its pictures beside the catalogue folder
        const QString c = m_catalog.path() + u"/catalog"_s;
        QDir().mkpath(m_catalog.path() + u"/assets/covers"_s);
        for (const QString &n : {u"home-assistant.jpg"_s, u"jellyfin.jpg"_s})
            QVERIFY(QFile::copy(u":/my.taos.store/assets/covers/"_s + n, m_catalog.path() + u"/assets/covers/"_s + n));
        writeFile(c + u"/snapshot.json"_s, jq("{'entries':[{'id':'n8n','name':'n8n','type':'service','tagline':'Automations without code'}]}"));
        writeFile(c + u"/art-index.json"_s, jq("{'icons':{},'iconExt':{},'families':[],'covers':['home-assistant','jellyfin'],'coverAlias':{'openclaw':'home-assistant','gitea':'jellyfin'}}"));
        writeFile(c + u"/curated.json"_s, jq("{'featured':'openclaw','shelves':{'popular':['searxng','gitea','n8n','uptime-kuma']}}"));
        qputenv("TAOS_STORE_CATALOG_DIR", c.toUtf8());
        const QString d = m_groups.path();
        writeFile(d + u"/catalog.json"_s, jq("{'ok':true,'apps':[{'id':'desk-sample','name':'Sample','type':'container-desktop-app','description':'A sample desktop app','publisher':'Example','homepage':'https://x.example/','licence':'Sample Terms of Service','licence_url':'https://x.example/terms','licence_required':true,'terms_note':'Proprietary','version':'apt','categories':['Development'],'can_update':true,'window_app_id':'desk-sample','grants':{}}]}"));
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

    void the_line_prefers_the_summary()
    {
        open({{u"searxng"_s, QJsonObject{{u"summary"_s, u"Search without being watched"_s}}},
              {u"openclaw"_s, QJsonObject{{u"summary"_s, u"An agent that answers you anywhere"_s}}}});
        QVERIFY(visibleByName(u"heroLine"_s));
        QCOMPARE(visibleByName(u"heroLine"_s)->property("text").toString(), u"An agent that answers you anywhere"_s);
        page(u"apps"_s);
        const auto line = [this](const QString &id) {
            QQuickItem *row = visibleByName(u"row-"_s + id);
            return row ? row->property("tagline").toString() : u"(no row)"_s;
        };
        QCOMPARE(line(u"searxng"_s), u"Search without being watched"_s);   // the summary
        QCOMPARE(line(u"n8n"_s), u"Automations without code"_s);           // else the curated tagline
        QCOMPARE(line(u"gitea"_s), u"Lightweight self-hosted Git service"_s);   // else the description
        QCOMPARE(visibleByName(u"row-searxng"_s)->property("source").toString(), u"Runs on your controller"_s);   // and where it comes from
        page(u"models"_s);
        QVERIFY(visibleByName(u"row-qwen3-8b"_s));
        QCOMPARE(visibleByName(u"row-qwen3-8b"_s)->property("source").toString(), QString());   // a model says nothing of the kind
        page(u"apps"_s, u"searxng"_s);
        QVERIFY(visibleByName(u"appLine"_s));
        QCOMPARE(visibleByName(u"appLine"_s)->property("text").toString(), u"Search without being watched"_s);
    }

    void the_popular_shelf_is_sorted_by_stars()
    {
        open();
        QCOMPARE(order({u"searxng"_s, u"gitea"_s, u"n8n"_s, u"uptime-kuma"_s}),
                 QStringList({u"n8n"_s, u"uptime-kuma"_s, u"gitea"_s, u"searxng"_s}));
        QVERIFY(findItem(m_win->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == u"Popular"_s; }));
    }

    void the_hero_opens_the_app()
    {
        open();
        QVERIFY(visibleByName(u"hero"_s));
        click(visibleByName(u"lookCloser"_s));
        QCOMPARE(m_win->property("detailId").toString(), u"openclaw"_s);
        page(u"discover"_s);
        click(visibleByName(u"hero"_s));
        QCOMPARE(m_win->property("detailId").toString(), u"openclaw"_s);
        QCOMPARE(m_fake->callsTo(u"/api/store/install-v2"_s).size(), 0);
    }

    void facts_that_are_missing_are_left_out()
    {
        open({{u"musicgen"_s, QJsonObject{{u"requires"_s, QJsonObject()}, {u"stars"_s, 0}, {u"version"_s, QString()}, {u"license"_s, QString()}}}});
        const auto facts = [this] {
            QStringList out;
            for (const char *f : {"memory", "space", "runs", "version", "licence", "stars"})
                if (visibleByName(u"fact-"_s + QLatin1String(f)))
                    out << QLatin1String(f);
            return out;
        };
        page(u"apps"_s, u"gitea"_s);
        QCOMPARE(facts(), QStringList({u"memory"_s, u"space"_s, u"runs"_s, u"version"_s, u"licence"_s, u"stars"_s}));
        page(u"apps"_s, u"musicgen"_s);
        QCOMPARE(facts(), QStringList({u"runs"_s}));
    }

    void one_get_button_component_for_every_place()
    {
        open({}, "[{'id':'desk-sample','name':'Sample','group':'default','installed_version':'1.0','licence_accepted':{'accepted_at':'2026-01-01T00:00:00Z'}}]");
        QStringList stray;
        int seen = 0;
        const auto look = [&] {
            static const QRegularExpression action(u"^(Install |Open |Update |Retry installing )|^Add (?!any website ).* as a web app$"_s);
            const auto items = findItems(m_win->contentItem(), [&](QQuickItem *i) {
                return i->isVisible() && i->property("accessibleName").toString().contains(action);
            });
            for (QQuickItem *i : items) {
                ++seen;
                if (!hasAncestorOfType(i, "GetButton"))
                    stray << i->property("accessibleName").toString();
            }
        };
        for (const auto &[section, detail, query] : {std::tuple{u"discover"_s, QString(), QString()},
                                                     std::tuple{u"apps"_s, QString(), QString()},
                                                     std::tuple{u"discover"_s, QString(), u"s"_s},
                                                     std::tuple{u"apps"_s, u"searxng"_s, QString()}}) {
            page(section, detail, query);
            look();
        }
        QVERIFY2(seen > 8, qPrintable(QString::number(seen)));
        QVERIFY2(stray.isEmpty(), qPrintable(stray.join(u", "_s)));
        // a newer version of a container app: the same component says Update, in the list too
        QVERIFY(QMetaObject::invokeMethod(engine(), "checkAppUpdate", Q_ARG(QString, u"desk-sample"_s)));
        page(u"apps"_s);
        QVERIFY(waitFor([this] { return byAccessible(u"Update Sample"_s) != nullptr; }));
        QVERIFY(hasAncestorOfType(byAccessible(u"Update Sample"_s), "GetButton"));
    }

    void nothing_is_cut_at_any_width_from_340_to_1600()
    {
        open();
        QStringList bad;
        const auto check = [&](const QString &what) {
            const auto items = findItems(m_win->contentItem(), [](QQuickItem *i) {
                return i->isVisible() && i->width() > 0 && i->height() > 0
                    && ((i->inherits("QQuickText") && !i->property("text").toString().isEmpty()) || i->property("accessibleName").isValid());
            });
            for (QQuickItem *i : items) {
                const QRectF r = i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
                if ((r.right() > m_win->width() + 1 || r.left() < -1) && !inSidewaysScroller(i)) {
                    const QString name = i->objectName().isEmpty() ? i->property("text").toString().left(30) : i->objectName();
                    bad << u"%1: '%2' %3..%4"_s.arg(what, name).arg(r.left()).arg(r.right());
                    break;
                }
            }
        };
        for (const int w : {340, 360, 390, 430, 520, 600, 700, 759, 760, 800, 900, 1000, 1100, 1240, 1400, 1600}) {
            m_win->resize(w, 800);
            for (const auto &[section, detail, query] : {std::tuple{u"discover"_s, QString(), QString()},
                                                         std::tuple{u"apps"_s, QString(), QString()},
                                                         std::tuple{u"apps"_s, u"gitea"_s, QString()},
                                                         std::tuple{u"discover"_s, u"desk-sample"_s, QString()},
                                                         std::tuple{u"installed"_s, QString(), QString()},
                                                         std::tuple{u"themes"_s, QString(), QString()},
                                                         std::tuple{u"discover"_s, QString(), u"search"_s}}) {
                page(section, detail, query);
                QCOMPARE(m_win->width(), w);
                check(u"%1 %2/%3/%4"_s.arg(w).arg(section, detail, query));
            }
        }
        QVERIFY2(bad.isEmpty(), qPrintable(u"\n"_s + bad.mid(0, 40).join(u"\n"_s) + u"\n(%1)"_s.arg(bad.size())));
    }

    void a_licence_question_still_comes_before_an_install()
    {
        open();
        const auto log = [this] {
            QFile f(m_groups.path() + u"/args.log"_s);
            return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()) : QString();
        };
        // a container app, pressed in the list: the row asks to review, and nothing is installed
        page(u"apps"_s);
        click(byAccessible(u"Install Sample"_s));
        QVERIFY(waitFor([this] { return byAccessible(u"Review what Sample needs before installing"_s) != nullptr; }));
        QVERIFY2(!log().contains(u"install desk-sample"_s), qPrintable(log()));
        click(byAccessible(u"Review what Sample needs before installing"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"licenceBlock"_s) != nullptr; }));
        QVERIFY2(!log().contains(u"install desk-sample"_s), qPrintable(log()));
        click(visibleByName(u"consentAccept"_s));
        QVERIFY(waitFor([&] { return log().contains(u"install desk-sample"_s); }));
        // a licence the controller asks for (412): the question comes, and only the answer sends `accepted`
        page(u"apps"_s, u"musicgen"_s);
        click(byAccessible(u"Install MusicGen"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"consentCard"_s) != nullptr; }));
        for (const QJsonValue &v : m_fake->callsTo(u"/api/store/install-v2"_s))
            QVERIFY(!v.toObject().value(u"body"_s).toObject().value(u"accepted"_s).toBool());
        click(visibleByName(u"consentAccept"_s));
        QVERIFY(waitFor([this] {
            const QJsonArray calls = m_fake->callsTo(u"/api/store/install-v2"_s);
            return !calls.isEmpty() && calls.last().toObject().value(u"body"_s).toObject().value(u"accepted"_s).toBool();
        }));
    }

    void a_long_licence_name_wraps_in_the_facts()
    {
        const QString name = u"Sample Terms of Service and Additional Conditions of Use"_s;
        open({{u"gitea"_s, QJsonObject{{u"license"_s, name}}}});
        m_win->resize(390, 844);
        page(u"apps"_s, u"gitea"_s);
        QQuickItem *fact = visibleByName(u"fact-licence"_s);
        QVERIFY(fact);
        QQuickItem *value = findItem(fact, [&](QQuickItem *i) { return i->property("text").toString() == name; });
        QVERIFY(value);
        QVERIFY2(!value->property("truncated").toBool(), "the licence is cut");
        QVERIFY(value->property("lineCount").toInt() > 1);
        const qreal bottom = value->mapToItem(fact, QPointF(0, value->height())).y();
        QVERIFY2(bottom <= fact->height() + 0.5, qPrintable(u"text ends at %1 of %2"_s.arg(bottom).arg(fact->height())));
    }

    void one_option_is_singular()
    {
        open({{u"searxng"_s, QJsonObject{{u"config_schema"_s, QJsonArray{QJsonObject{{u"name"_s, u"a"_s}}, QJsonObject{{u"name"_s, u"b"_s}}}}}}});
        const auto settings = [this](const QString &id) {
            page(u"apps"_s, id);
            QVariantList rows;
            QMetaObject::invokeMethod(engine(), "asks", Q_RETURN_ARG(QVariantList, rows), Q_ARG(QString, id));
            for (const QVariant &r : rows)
                if (r.toMap().value(u"label"_s).toString() == u"Settings"_s)
                    return r.toMap().value(u"value"_s).toString();
            return QString();
        };
        QVERIFY(waitFor([&] { return !settings(u"gitea"_s).isEmpty(); }));
        QCOMPARE(settings(u"gitea"_s), u"1 option to set after installing"_s);
        QVERIFY(waitFor([&] { return !settings(u"searxng"_s).isEmpty(); }));
        QCOMPARE(settings(u"searxng"_s), u"2 options to set after installing"_s);
    }

    void the_device_keeps_its_abbreviations_in_capitals()
    {
        for (const auto &[profile, words] : {std::pair{u"cpu-only"_s, u"CPU only"_s}, std::pair{u"x86-cuda-12gb"_s, u"x86 CUDA 12 GB"_s},
                                             std::pair{u"arm-npu-16gb"_s, u"ARM NPU 16 GB"_s}}) {
            open({}, "[]", profile);
            QVERIFY(waitFor([this] { return !engine()->property("profileId").toString().isEmpty(); }));
            QCOMPARE(m_win->property("deviceText").toString(), words);
        }
    }

    void web_app_names_take_two_lines()
    {
        open();
        QQuickItem *cell = visibleByName(u"disc-whatsapp-web"_s);
        QVERIFY(cell);
        QQuickItem *name = findItem(cell, [](QQuickItem *i) { return i->property("text").toString() == u"WhatsApp Web"_s; });
        QVERIFY(name);
        QCOMPARE(name->property("maximumLineCount").toInt(), 2);
        QVERIFY2(!name->property("truncated").toBool(), "the name is cut");
    }

    void installed_has_one_group_of_each_kind()
    {
        open({}, "[{'id':'desk-sample','name':'Sample','group':'default','installed_version':'1.0','licence_accepted':{'accepted_at':'2026-01-01T12:00:00Z'}}]");
        page(u"installed"_s);
        QQuickItem *list = visibleByName(u"list-installed"_s);
        QVERIFY(list);
        QVariant model = list->property("model");
        if (model.metaType() == QMetaType::fromType<QJSValue>())
            model = model.value<QJSValue>().toVariant();
        QStringList headers;
        for (const QVariant &r : model.toList())
            if (r.toMap().value(u"isHeader"_s).toBool())
                headers << r.toMap().value(u"label"_s).toString();
        QVERIFY2(!headers.isEmpty() && headers.removeDuplicates() == 0, qPrintable(headers.join(u", "_s)));
        QCOMPARE(engine()->property("revision").isValid(), true);
        QVariantMap app;
        QMetaObject::invokeMethod(engine(), "app", Q_RETURN_ARG(QVariantMap, app), Q_ARG(QString, u"desk-sample"_s));
        QCOMPARE(app.value(u"licenceAcceptedText"_s).toString(), u"Accepted 1 January 2026"_s);
    }

    void no_qml_warnings_on_the_page()
    {
        g_warnings.clear();
        const QtMessageHandler old = qInstallMessageHandler(keepWarnings);
        open();
        for (const int w : {390, 800, 1240}) {
            m_win->resize(w, 800);
            for (const char *s : {"discover", "apps", "agents", "mcp", "models", "themes", "plugins", "installed", "updates"})
                page(QString::fromLatin1(s));
            for (const char *id : {"youtube", "searxng", "gitea", "qwen3-8b", "desk-sample", "openclaw", "no-such-app"})
                page(u"apps"_s, QString::fromLatin1(id));
            page(u"discover"_s, {}, u"search"_s);
            page(u"discover"_s, {}, u"zzzzz"_s);
        }
        qInstallMessageHandler(old);
        const QStringList qml = g_warnings.filter(QRegularExpression(u"qrc:|QML|TypeError|ReferenceError|Binding loop"_s));
        QVERIFY2(qml.isEmpty(), qPrintable(u"\n"_s + QStringList(qml.mid(0, 20)).join(u"\n"_s)));
    }
};

QTEST_MAIN(TstStoreLook)
#include "tst_store_look.moc"

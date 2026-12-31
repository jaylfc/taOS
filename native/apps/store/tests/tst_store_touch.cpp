// SPDX-License-Identifier: AGPL-3.0-or-later
// Store: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
#include <QTemporaryDir>

#include "apphost.h"
#include "storeengine.h"
#include "touchwalk.h"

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
} // namespace

class TstStoreTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QTemporaryDir m_home, m_groups;

    QQuickItem *visibleByName(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QQuickItem *byAccessible(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->property("accessibleName").toString() == name && i->isVisible(); });
    }
    void press(QQuickItem *b)
    {
        QVERIFY(b);
        QMetaObject::invokeMethod(b, "clicked");
        QTest::qWait(500);
    }
    void open()
    {
        delete m_host;
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/taos"_s).removeRecursively();
        QDir(qEnvironmentVariable("XDG_DATA_HOME") + u"/applications"_s).removeRecursively();
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, true}, {u"outcome"_s, QJsonObject()}, {u"install_delay_ms"_s, 0}, {u"catalog_fail"_s, 0}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.store"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.store/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
        QVERIFY(waitFor([this] {
            QObject *e = m_win->property("engine").value<QObject *>();
            return e && e->property("loaded").toBool();   // the sidebar is hidden on a phone
        }));
        QTest::qWait(400);
    }
    void detail(const QString &id)
    {
        m_win->setProperty("detailId", id);
        QTest::qWait(900);
    }

    // what the touch walk's measure says of the controls in one part of the page, without walking all of it
    QStringList takenReaches(QQuickItem *root)
    {
        touch::Walker walker(m_win, touch::look(qmlEngine(m_win), u"Look.minHit"_s).toReal());
        walker.root = root;
        QStringList bad;
        for (const touch::Row &row : walker.run().rows)
            bad << row.type + u' ' + row.label + u": "_s + row.by;
        return bad;
    }
    // the gap between the bottom of one item and the top of the next
    qreal gapBetween(const QString &upper, const QString &lower)
    {
        return touch::sceneRect(visibleByName(lower)).top() - touch::sceneRect(visibleByName(upper)).bottom();
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_home.isValid() && m_groups.isValid());
        const QString r = m_home.path();
        qputenv("HOME", r.toUtf8());
        qputenv("XDG_DATA_HOME", (r + u"/data"_s).toUtf8());
        qputenv("XDG_CONFIG_HOME", (r + u"/config"_s).toUtf8());
        qputenv("TAOS_WEBAPP_BROWSER", QByteArray(FAKE_BROWSER));
        qputenv("TAOS_WEBAPP_NO_NETWORK", "1");
        qputenv("FAKE_BROWSER_STOP", (r + u"/stop"_s).toUtf8());
        qputenv("TAOS_STORE_WEBAPPS", QByteArray(WEBAPPS_JSON));
        const QString d = m_groups.path();
        writeFile(d + u"/catalog.json"_s, jq("{'ok':true,'apps':[{'id':'desk-sample','name':'Sample','type':'container-desktop-app','description':'A sample desktop app','publisher':'Example','homepage':'https://x.example/','licence':'Sample Terms of Service','licence_url':'https://x.example/terms','licence_required':true,'terms_note':'Proprietary','version':'apt','categories':['Development'],'can_update':true,'window_app_id':'desk-sample','grants':{}}]}"));
        writeFile(d + u"/list.json"_s, jq("{'ok':true,'apps':[]}"));
        writeFile(d + u"/groups.json"_s, jq("{'ok':true,'groups':[{'name':'default','display_name':'My apps','state':'running','apps':[]},{'name':'dev-apps','display_name':'Dev apps','state':'running','apps':[]}]}"));
        qputenv("TAOS_APPGROUPS_BIN", QByteArray(FAKE_APPGROUPS));
        qputenv("FAKE_AG_DIR", d.toUtf8());
        Taos::Store::registerStoreQmlTypes();
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        open();
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void sections_data()
    {
        QTest::addColumn<QString>("section");
        for (const char *s : {"discover", "apps", "agents", "mcp", "models", "themes", "plugins", "installed", "updates"})
            QTest::newRow(s) << QString::fromLatin1(s);
    }
    void sections()
    {
        QFETCH(QString, section);
        open();
        m_win->setProperty("section", section);
        QTest::qWait(900);
        TOUCH_PAGE(m_win, "store", section);
    }
    void details_data()
    {
        QTest::addColumn<QString>("id");
        QTest::newRow("detail-webapp") << u"youtube"_s;
        QTest::newRow("detail-docker") << u"searxng"_s;
        QTest::newRow("detail-model") << u"qwen3-8b"_s;
    }
    void details()
    {
        QFETCH(QString, id);
        open();
        detail(id);
        TOUCH_PAGE(m_win, "store", QString::fromLatin1(QTest::currentDataTag()));
    }
    void add_website()
    {
        open();
        QVERIFY(QMetaObject::invokeMethod(m_win, "applyArgs", Q_ARG(QVariant, QStringList({u"--section"_s, u"webapps"_s, u"--add-website"_s}))));
        QTest::qWait(700);
        TOUCH_PAGE(m_win, "store", u"add-website"_s);
    }
    void sign_in_popover()
    {
        open();
        QObject *popover = m_win->findChild<QObject *>(u"signInPopover"_s);
        QVERIFY(popover);
        QVERIFY(QMetaObject::invokeMethod(popover, "open"));
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "store", u"sign-in"_s);
    }
    // the group picker's new-group field and buttons, typed into so that Create is a button too
    void group_picker_reaches()
    {
        QStringList bad;
        open();
        detail(u"desk-sample"_s);
        press(byAccessible(u"Install Sample"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"consentCard"_s) && visibleByName(u"newGroupButton"_s); }));
        touch::settle(m_win);
        bad = takenReaches(visibleByName(u"consentCard"_s));
        QVERIFY2(bad.isEmpty(), qPrintable(u"the consent card: "_s + bad.join(u"; "_s)));
        // a desktop keeps its 6 px
        m_win->resize(touch::Desktop);
        touch::settle(m_win);
        QCOMPARE(gapBetween(u"group-dev-apps"_s, u"newGroupButton"_s), 6.0);
        m_win->resize(touch::Phone);
        touch::settle(m_win);
        press(visibleByName(u"newGroupButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"groupNameField"_s) != nullptr; }));
        visibleByName(u"groupNameField"_s)->setProperty("text", u"Dev things"_s);
        touch::settle(m_win);
        QVERIFY(visibleByName(u"createGroupButton"_s)->isEnabled());
        qInfo() << "field to buttons" << gapBetween(u"groupNameField"_s, u"createGroupButton"_s);
        bad = takenReaches(visibleByName(u"consentCard"_s));
        QVERIFY2(bad.isEmpty(), qPrintable(u"the new-group field: "_s + bad.join(u"; "_s)));
        m_win->resize(touch::Desktop);
        touch::settle(m_win);
        QCOMPARE(gapBetween(u"groupNameField"_s, u"createGroupButton"_s), 6.0);
        m_win->resize(touch::Phone);
        touch::settle(m_win);
        // a line of text between the two: the room is not added on top of it
        QObject *engine = m_win->property("engine").value<QObject *>();
        QVERIFY(QMetaObject::invokeMethod(engine, "createAppGroup", Q_ARG(QString, u"123"_s)));
        touch::settle(m_win);
        const qreal withLine = gapBetween(u"groupNameField"_s, u"createGroupButton"_s);
        qInfo() << "field to buttons with a line between" << withLine;
        bad = takenReaches(visibleByName(u"consentCard"_s));
        QVERIFY2(bad.isEmpty(), qPrintable(u"with a line between: "_s + bad.join(u"; "_s)));
        QVERIFY2(withLine < 50, qPrintable(QString::number(withLine)));
    }
    // the consent card with the group choices and the licence, its new-group field, and Move to group
    void groups()
    {
        open();
        detail(u"desk-sample"_s);
        press(byAccessible(u"Install Sample"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"consentCard"_s) && visibleByName(u"group-dev-apps"_s); }));
        QStringList failed;
        const auto page = [&](const QString &name) {
            const QString error = touch::check(m_win, u"store"_s, name);
            if (!error.isEmpty())
                failed << name + u": "_s + error;
        };
        page(u"consent"_s);
        press(visibleByName(u"newGroupButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"groupNameField"_s) != nullptr; }));
        page(u"new-group"_s);
        press(visibleByName(u"group-dev-apps"_s));
        writeFile(m_groups.path() + u"/list.json"_s,
                  jq("{'ok':true,'apps':[{'id':'desk-sample','name':'Sample','group':'dev-apps','installed_version':'1.0'}]}"));
        press(visibleByName(u"consentAccept"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"moveToGroup"_s) != nullptr; }));
        page(u"installed-detail"_s);
        press(visibleByName(u"moveToGroup"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"moveButton"_s) != nullptr; }));
        page(u"move-to-group"_s);
        QVERIFY2(failed.isEmpty(), qPrintable(failed.join(u"; "_s)));
    }
    // a web app of one's own: its strip open, then the row that renames it, then the row that asks before removing
    void web_app_instance()
    {
        open();
        m_win->setProperty("section", u"apps"_s);
        QTest::qWait(900);
        press(byAccessible(u"Add YouTube as a web app"_s));
        const auto own = [this] {
            return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName().startsWith(u"instance-"_s) && i->isVisible(); });
        };
        QVERIFY(waitFor([&] { return own() != nullptr; }, 10000));
        press(own());
        QVERIFY(waitFor([this] { return visibleByName(u"renameButton"_s) != nullptr; }));
        QStringList failed;
        const auto page = [&](const QString &name) {
            const QString error = touch::check(m_win, u"store"_s, name);
            if (!error.isEmpty())
                failed << name + u": "_s + error;
        };
        page(u"web-app-open"_s);
        press(visibleByName(u"renameButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"renameSave"_s) != nullptr; }));
        page(u"web-app-rename"_s);
        press(findItem(m_win->contentItem(), [](QQuickItem *b) {
            return b->isVisible() && b->property("pressed").isValid() && b->property("text").toString() == u"Cancel"_s;
        }));
        QVERIFY(waitFor([this] { return visibleByName(u"removeButton"_s) != nullptr; }));
        press(visibleByName(u"removeButton"_s));
        QVERIFY(waitFor([this] { return visibleByName(u"confirmButton"_s) != nullptr; }));
        page(u"web-app-remove"_s);
        QVERIFY2(failed.isEmpty(), qPrintable(failed.join(u"; "_s)));
    }
};

TOUCH_MAIN(TstStoreTouch)
#include "tst_store_touch.moc"

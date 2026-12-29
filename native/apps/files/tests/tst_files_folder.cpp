// SPDX-License-Identifier: AGPL-3.0-or-later
// The controller's places, against the stand-in: each asks exactly its own route, a place without rename
// sends none, every state, late answers and changes while open.
#include "filestest.h"
#include "placefolder.h"

using Taos::FilesApp::PlaceFolder;

class TstFilesFolder : public QObject
{
    Q_OBJECT
    Stage *m_s = nullptr;
    PlaceFolder *m_f = nullptr;

    bool show(const QString &place)
    {
        m_f->setProperty("location", place);
        m_f->setProperty("active", true);
        return waitFor([&] { return prop(m_f, "state") != u"loading"_s; });
    }
    int posts()
    {
        int n = 0;
        for (const QString &r : m_s->asked())
            n += !r.startsWith(u"GET "_s);
        return n;
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_s = new Stage;
        QVERIFY(m_s->host.waitSignedIn());
    }
    void cleanupTestCase() { delete m_s; }
    void init()
    {
        m_s->seed();
        m_f = new PlaceFolder;
        m_f->setClient(m_s->client());
    }
    void cleanup() { delete m_f; }

    void each_place_asks_exactly_its_own_routes_data()
    {
        QTest::addColumn<QString>("place");
        QTest::addColumn<QString>("first");
        QTest::addColumn<QStringList>("routes");
        const auto three = [](const QString &root) {
            return QStringList{u"GET "_s + root + u"/files"_s, u"GET "_s + root + u"/files/watch"_s,
                               u"GET "_s + root + u"/stats"_s};
        };
        QTest::newRow("workspace") << u"workspace"_s << u"plans"_s << three(u"/api/workspace"_s);
        QTest::newRow("agent") << u"agent:mira"_s << u"notes.md"_s << three(u"/api/agents/mira/workspace"_s);
        QTest::newRow("project") << u"project:bakery"_s << u"board.md"_s << three(u"/api/projects/bakery"_s);
        QTest::newRow("pictures") << u"photos"_s << u"cat.png"_s << QStringList{u"GET /api/photos/files"_s};
        QTest::newRow("shared") << u"shared:Family"_s << u"list.txt"_s
                                << QStringList{u"GET /api/shared-folders/Family/files"_s};
    }
    void each_place_asks_exactly_its_own_routes()
    {
        QFETCH(QString, place);
        QFETCH(QString, first);
        QFETCH(QStringList, routes);
        QVERIFY(show(place));
        QCOMPARE(prop(m_f, "state"), u"ready"_s);
        QCOMPARE(namesOf(m_f).value(0), first);
        QTest::qWait(300);
        QStringList asked = m_s->asked();
        asked.removeDuplicates();
        asked.sort();
        routes.sort();
        QCOMPARE(asked, routes);
    }
    void a_shared_folder_has_sizes_in_bytes()
    {
        QVERIFY(show(u"shared:Family"_s));
        m_f->select(u"list.txt"_s);
        QCOMPARE(m_f->selected().value(u"size"_s).toDouble(), 524288.0);
        QCOMPARE(m_f->can(), QStringList{u"list"_s});
    }
    void rename_only_where_there_is_a_route_data()
    {
        QTest::addColumn<QString>("place");
        QTest::addColumn<QString>("name");
        QTest::newRow("agent") << u"agent:mira"_s << u"notes.md"_s;
        QTest::newRow("project") << u"project:bakery"_s << u"board.md"_s;
        QTest::newRow("pictures") << u"photos"_s << u"cat.png"_s;
        QTest::newRow("shared") << u"shared:Family"_s << u"list.txt"_s;
    }
    void rename_only_where_there_is_a_route()
    {
        QFETCH(QString, place);
        QFETCH(QString, name);
        QVERIFY(show(place));
        QVERIFY(!m_f->can().contains(u"rename"_s));
        QVERIFY(!m_f->rename(name, u"other"_s));
        QVERIFY(!m_f->copy(name, u""_s, u"other"_s));
        QVERIFY(!m_f->actionError().isEmpty());
        QTest::qWait(150);
        QCOMPARE(posts(), 0);
        // the control: the workspace has both routes
        QVERIFY(show(u"workspace"_s));
        QVERIFY(m_f->rename(u"desk.txt"_s, u"other"_s));
        QVERIFY(waitFor([&] { return !m_f->busy(); }));
        QCOMPARE(m_f->actionError(), QString());
        QVERIFY(m_s->asked().contains(u"POST /api/workspace/rename"_s));
    }
    void workspace_rename_and_copy_refuse_a_name_that_is_there()
    {
        QVERIFY(show(u"workspace"_s));
        QVERIFY(!m_f->rename(u"desk.txt"_s, u"plans"_s));
        QVERIFY(!m_f->copy(u"desk.txt"_s, u""_s, u"plans"_s));
        QTest::qWait(150);
        QCOMPARE(posts(), 0);
        QVERIFY(m_f->copy(u"desk.txt"_s, u"plans"_s));
        QVERIFY(waitFor([&] { return !m_f->busy(); }));
        QJsonObject body;
        for (const QJsonValue &v : m_s->requests())
            if (v.toObject().value(u"path"_s) == u"/api/workspace/copy"_s)
                body = v.toObject().value(u"body"_s).toObject();
        QCOMPARE(body, (QJsonObject{{u"src"_s, u"desk.txt"_s}, {u"dst"_s, u"plans/desk.txt"_s}}));
        // the controller's own refusal is said
        m_s->knob({{u"status"_s, QJsonObject{{u"/api/workspace/rename"_s, 409}}}});
        QVERIFY(m_f->rename(u"desk.txt"_s, u"new"_s));
        QVERIFY(waitFor([&] { return !m_f->busy(); }));
        QVERIFY(!m_f->actionError().isEmpty());
    }
    void new_folder_and_bin_use_the_places_routes()
    {
        QVERIFY(show(u"project:bakery"_s));
        QVERIFY(m_f->newFolder(u"art"_s));
        QVERIFY(waitFor([&] { return !m_f->busy(); }));
        QVERIFY(m_s->asked().contains(u"POST /api/projects/bakery/mkdir"_s));
        QVERIFY(show(u"photos"_s));
        QVERIFY(!m_f->newFolder(u"art"_s));
        QVERIFY(m_f->moveToBin(u"cat.png"_s));
        QVERIFY(waitFor([&] { return !m_f->busy(); }));
        QVERIFY(m_s->asked().contains(u"DELETE /api/photos/files/cat.png"_s));
        QVERIFY(show(u"shared:Family"_s));
        const int before = posts();
        QVERIFY(!m_f->moveToBin(u"list.txt"_s));
        QTest::qWait(150);
        QCOMPARE(posts(), before);
    }
    void states_of_every_place_data()
    {
        QTest::addColumn<QString>("place");
        QTest::addColumn<int>("status");
        QTest::addColumn<QString>("state");
        QTest::addColumn<QString>("reason");
        for (const char *p : {"workspace", "photos", "shared:Family"}) {
            const QString place = QString::fromLatin1(p);
            QTest::addRow("%s offline", p) << place << 0 << u"error"_s << u"offline"_s;
            QTest::addRow("%s signed out", p) << place << 401 << u"error"_s << u"signedout"_s;
            QTest::addRow("%s refused", p) << place << 403 << u"refused"_s << u"refused"_s;
        }
    }
    void states_of_every_place()
    {
        QFETCH(QString, place);
        QFETCH(int, status);
        QFETCH(QString, state);
        QFETCH(QString, reason);
        Taos::Client stranger(hostOptions(m_s->fake.url()));
        if (status == 401)
            m_f->setClient(&stranger);
        else if (status)
            m_s->knob({{u"status"_s, QJsonObject{{u"/api/"_s, status}}}});
        else
            m_s->knob({{u"down"_s, true}});
        QVERIFY(show(place));
        QCOMPARE(prop(m_f, "state"), state);
        QCOMPARE(prop(m_f, "reason"), reason);
        QVERIFY(!prop(m_f, "errorText").isEmpty());
        QCOMPARE(m_f->count(), 0);
        QVERIFY(!prop(m_f, "errorText").contains(u"127.0.0.1"_s));
        // the control: the same place when all is well
        m_s->knob({{u"down"_s, false}, {u"status"_s, QJsonObject()}});
        m_f->setClient(m_s->client());
        m_f->refresh();
        QVERIFY(waitFor([&] { return prop(m_f, "state") == u"ready"_s && m_f->count() > 0; }));
        QCOMPARE(prop(m_f, "reason"), QString());
    }
    void an_empty_place_says_empty_after_loading()
    {
        m_s->knob({{u"set"_s, QJsonObject{{u"photos"_s, QJsonArray()}}},
                   {u"hold"_s, QJsonObject{{u"path"_s, u"/api/photos"_s}, {u"ms"_s, 300}}}});
        m_f->setProperty("location", u"photos"_s);
        m_f->setProperty("active", true);
        QCOMPARE(prop(m_f, "state"), u"loading"_s);
        QVERIFY(waitFor([&] { return prop(m_f, "state") == u"ready"_s; }));
        QCOMPARE(prop(m_f, "reason"), u"empty"_s);
    }
    void a_late_answer_of_an_earlier_place_changes_nothing()
    {
        m_s->knob({{u"hold"_s, QJsonObject{{u"path"_s, u"/api/shared-folders"_s}, {u"ms"_s, 600}}}});
        m_f->setProperty("location", u"shared:Family"_s);
        m_f->setProperty("active", true);
        QVERIFY(waitFor([&] { return !m_s->asked().isEmpty(); }));
        QVERIFY(show(u"photos"_s));
        QTest::qWait(900);
        QCOMPARE(namesOf(m_f), QStringList{u"cat.png"_s});
    }
    void a_change_on_the_controller_shows_while_open()
    {
        QVERIFY(show(u"workspace"_s));
        const QJsonArray now{QJsonObject{{u"name"_s, u"later.txt"_s}, {u"is_dir"_s, false}, {u"size"_s, 1}}};
        m_s->knob({{u"set"_s, QJsonObject{{u"workspace"_s, now}}}});
        QVERIFY(waitFor([&] { return namesOf(m_f) == QStringList{u"later.txt"_s}; }));
    }
    void this_computer_lists_with_the_controller_off()
    {
        writeFile(qEnvironmentVariable("TEST_HOME") + u"/off/here.txt"_s);
        m_s->knob({{u"down"_s, true}});
        QVERIFY(show(u"here:"_s + qEnvironmentVariable("TEST_HOME") + u"/off"_s));
        QCOMPARE(namesOf(m_f), QStringList{u"here.txt"_s});
        QVERIFY(m_s->asked().isEmpty());
    }
};

FILES_TEST_MAIN(TstFilesFolder)
#include "tst_files_folder.moc"

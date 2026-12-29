// SPDX-License-Identifier: AGPL-3.0-or-later
// The list at the side, against the stand-in: the four groups, what each entry says and can do, the states,
// late answers and changes. This computer is there with or without the controller.
#include "filestest.h"
#include "placesengine.h"

using Taos::FilesApp::PlacesEngine;

class TstFilesPlaces : public QObject
{
    Q_OBJECT
    Stage *m_s = nullptr;
    PlacesEngine *m_p = nullptr;

    QList<QVariantMap> all() const
    {
        QList<QVariantMap> out;
        for (int i = 0; i < m_p->rows()->rowCount(); ++i)
            out << m_p->rows()->get(i);
        return out;
    }
    QStringList ids(const QString &group = {}) const
    {
        QStringList out;
        for (const QVariantMap &r : all())
            if (group.isEmpty() || r.value(u"group"_s) == group)
                out << r.value(u"id"_s).toString();
        return out;
    }
    QVariantMap row(const QString &id) const
    {
        for (const QVariantMap &r : all())
            if (r.value(u"id"_s) == id)
                return r;
        return {};
    }
    QString text(const QString &id, const char *key) const { return row(id).value(QLatin1String(key)).toString(); }
    QStringList can(const QString &id) const { return row(id).value(u"can"_s).toStringList(); }
    QString groupState(const QString &group) const
    {
        for (const QVariant &g : m_p->groups())
            if (g.toMap().value(u"group"_s) == group)
                return g.toMap().value(u"state"_s).toString();
        return {};
    }
    bool load()
    {
        m_p->setActive(true);
        return waitFor([&] { return m_p->state() != u"loading"_s; });
    }
    void sit(const QString &here) { m_s->knob({{u"sitting"_s, QJsonObject{{u"controller"_s, u"hub"_s}, {u"here"_s, here}}}}); }

private Q_SLOTS:
    void initTestCase()
    {
        const QString home = qEnvironmentVariable("TEST_HOME");
        for (const char *d : {"Pics", "Documents", "Downloads"})
            QDir().mkpath(home + u'/' + QLatin1String(d));
        writeFile(home + u"/.config/user-dirs.dirs"_s,
                  "XDG_PICTURES_DIR=\"$HOME/Pics\"\nXDG_DOCUMENTS_DIR=\"$HOME/Documents\"\n"
                  "XDG_DOWNLOAD_DIR=\"$HOME/Downloads\"\n");
        m_s = new Stage;
        QVERIFY(m_s->host.waitSignedIn());
    }
    void cleanupTestCase() { delete m_s; }
    void init()
    {
        m_s->seed();
        sit(u"bench"_s);
        m_p = new PlacesEngine;
        m_p->setClient(m_s->client());
    }
    void cleanup() { delete m_p; }

    void four_groups_in_order()
    {
        QVERIFY(load());
        QVERIFY(waitFor([&] { return text(u"here"_s, "name") == u"bench"_s; }));
        QStringList groups;
        for (const QVariantMap &r : all())
            if (groups.isEmpty() || groups.last() != r.value(u"group"_s).toString())
                groups << r.value(u"group"_s).toString();
        QCOMPARE(groups, (QStringList{u"devices"_s, u"places"_s, u"shared"_s, u"bin"_s}));
        QCOMPARE(ids(u"devices"_s), (QStringList{u"here"_s, u"controller"_s, u"workspace"_s, u"pictures"_s,
                                                 u"device:worker:attic:aaaa"_s}));
        QCOMPARE(ids(u"places"_s), (QStringList{u"place:home"_s, u"place:pictures"_s, u"place:documents"_s,
                                                u"place:downloads"_s}));
        QCOMPARE(ids(u"shared"_s), (QStringList{u"shared:Family"_s, u"project:bakery"_s, u"agent:mira"_s}));
        QCOMPARE(ids(u"bin"_s), (QStringList{u"bin:here"_s, u"bin:workspace"_s, u"bin:photos"_s, u"bin:agent:mira"_s}));
    }
    void each_entry_says_what_it_is_and_what_it_can_do()
    {
        QVERIFY(load());
        QVERIFY(waitFor([&] { return text(u"here"_s, "name") == u"bench"_s; }));
        const QString home = qEnvironmentVariable("TEST_HOME");
        QCOMPARE(text(u"here"_s, "location"), u"here:"_s + home);
        QVERIFY(can(u"here"_s).contains(u"rename"_s));
        QCOMPARE(text(u"controller"_s, "name"), u"hub"_s);
        QCOMPARE(text(u"controller"_s, "state"), u"online"_s);
        QCOMPARE(text(u"workspace"_s, "location"), u"workspace"_s);
        QCOMPARE(text(u"workspace"_s, "name"), u"My Workspace"_s);
        QCOMPARE(text(u"workspace"_s, "parent"), u"controller"_s);
        QCOMPARE(text(u"pictures"_s, "location"), u"photos"_s);
        const QString away = u"device:worker:attic:aaaa"_s;
        QCOMPARE(text(away, "name"), u"attic"_s);
        QCOMPARE(text(away, "state"), u"away"_s);
        QCOMPARE(text(away, "stateText"), u"Not connected yet"_s);
        QCOMPARE(text(away, "location"), QString());
        QCOMPARE(can(away), QStringList());
        QCOMPARE(row(away).value(u"lastSeen"_s).toDouble(), 1700000000.0);
        QCOMPARE(text(u"place:pictures"_s, "name"), u"Pics"_s);
        QCOMPARE(text(u"place:pictures"_s, "location"), u"here:"_s + home + u"/Pics"_s);
        QCOMPARE(text(u"agent:mira"_s, "name"), u"Mira"_s);
        QCOMPARE(text(u"project:bakery"_s, "name"), u"Bakery Game"_s);
        QVERIFY(can(u"shared:Family"_s) == QStringList{u"list"_s});
        QVERIFY(can(u"workspace"_s).contains(u"rename"_s));
        QVERIFY(!can(u"project:bakery"_s).contains(u"rename"_s));
        // nothing to open in a bin yet
        QCOMPARE(can(u"bin:workspace"_s), QStringList());
    }
    void a_device_online_but_not_this_one_is_not_connected_yet()
    {
        sit(u""_s); // sitting at the controller itself
        QVERIFY(load());
        QVERIFY(waitFor([&] { return text(u"here"_s, "name") == u"hub"_s; }));
        QVERIFY(row(u"here"_s).value(u"isController"_s).toBool());
        QVERIFY(row(u"controller"_s).isEmpty());
        QCOMPARE(text(u"workspace"_s, "parent"), u"here"_s);
        const QString other = u"device:worker:bench:aaaa"_s;
        QCOMPARE(text(other, "state"), u"online"_s);
        QCOMPARE(text(other, "stateText"), u"Not connected yet"_s);
        QCOMPARE(can(other), QStringList());
    }
    void an_older_controller_without_machine_ids_still_lists()
    {
        m_s->seed(); // no this-computer route (404) and no ids on the rows
        QVERIFY(load());
        QVERIFY(waitFor([&] { return text(u"here"_s, "name") == u"This computer"_s; }));
        QCOMPARE(m_p->state(), u"ready"_s);
        QCOMPARE(text(u"controller"_s, "name"), u"Controller"_s);
        QVERIFY(!row(u"here"_s).value(u"isController"_s).toBool());
        // which of them is this computer is not known, so none is taken for it
        QCOMPARE(ids(u"devices"_s), (QStringList{u"here"_s, u"controller"_s, u"workspace"_s, u"pictures"_s,
                                                 u"device:name:attic"_s, u"device:name:bench"_s}));
    }
    void it_asks_exactly_these_routes_and_shows_no_address()
    {
        QVERIFY(load());
        QVERIFY(waitFor([&] { return m_s->asked().size() >= 6; }));
        QTest::qWait(200);
        QStringList asked = m_s->asked();
        asked.removeDuplicates();
        asked.sort();
        QCOMPARE(asked, (QStringList{u"GET /api/agents"_s, u"GET /api/cluster/this-computer"_s,
                                     u"GET /api/cluster/workers"_s, u"GET /api/files/locations"_s,
                                     u"GET /api/projects"_s, u"GET /api/shared-folders"_s}));
        QJsonArray rows;
        for (const QVariantMap &r : all())
            rows << QJsonObject::fromVariantMap(r);
        const QByteArray said = QJsonDocument(rows).toJson();
        for (const char *address : {"http", ".invalid", "127.0.0.1", ":7000"})
            QVERIFY2(!said.contains(address), address);
    }
    void with_the_controller_off_this_computer_is_still_there()
    {
        m_s->knob({{u"down"_s, true}});
        QVERIFY(load());
        QCOMPARE(m_p->state(), u"offline"_s);
        QVERIFY(can(u"here"_s).contains(u"list"_s));
        QCOMPARE(ids(u"places"_s).size(), 4);
        QCOMPARE(text(u"controller"_s, "state"), u"offline"_s);
        QCOMPARE(text(u"controller"_s, "stateText"), u"taOS is not reachable"_s);
        QCOMPARE(text(u"workspace"_s, "state"), u"offline"_s);
        QCOMPARE(groupState(u"shared"_s), u"offline"_s);
        QCOMPARE(groupState(u"places"_s), u"ready"_s);
        QCOMPARE(ids(u"shared"_s), QStringList());
        // the control: it comes back
        m_s->knob({{u"down"_s, false}});
        m_p->refresh();
        QVERIFY(waitFor([&] { return m_p->state() == u"ready"_s; }));
        QCOMPARE(groupState(u"shared"_s), u"ready"_s);
        QCOMPARE(text(u"workspace"_s, "state"), u"ready"_s);
    }
    void going_away_while_open_keeps_the_names_and_says_why()
    {
        QVERIFY(load());
        QVERIFY(waitFor([&] { return !row(u"device:worker:attic:aaaa"_s).isEmpty(); }));
        m_s->knob({{u"down"_s, true}});
        m_p->refresh();
        QVERIFY(waitFor([&] { return m_p->state() == u"offline"_s; }));
        QCOMPARE(text(u"device:worker:attic:aaaa"_s, "state"), u"unknown"_s);
        QCOMPARE(text(u"device:worker:attic:aaaa"_s, "stateText"), u"taOS is not reachable"_s);
        QCOMPARE(text(u"project:bakery"_s, "state"), u"offline"_s);
    }
    void signed_out_and_refused_say_so_data()
    {
        QTest::addColumn<int>("status");
        QTest::addColumn<QString>("state");
        QTest::newRow("refused") << 403 << u"refused"_s;
    }
    void signed_out_and_refused_say_so()
    {
        QFETCH(int, status);
        QFETCH(QString, state);
        m_s->knob({{u"status"_s, QJsonObject{{u"/api/shared-folders"_s, status}}}});
        QVERIFY(load());
        QVERIFY(waitFor([&] { return groupState(u"shared"_s) == state; }));
        QVERIFY(row(u"shared:Family"_s).isEmpty());
        QVERIFY(!row(u"project:bakery"_s).isEmpty()); // what did answer is shown
        QCOMPARE(text(u"project:bakery"_s, "state"), u"ready"_s);
        QVERIFY(can(u"here"_s).contains(u"list"_s));
    }
    void signed_out_says_so_and_this_computer_stays()
    {
        Taos::Client stranger(hostOptions(m_s->fake.url()));
        m_p->setClient(&stranger);
        QVERIFY(load());
        QCOMPARE(m_p->state(), u"signedout"_s);
        QCOMPARE(groupState(u"shared"_s), u"signedout"_s);
        QCOMPARE(ids(u"shared"_s), QStringList());
        QCOMPARE(text(u"workspace"_s, "stateText"), u"Not signed in"_s);
        QVERIFY(can(u"here"_s).contains(u"list"_s));
        m_p->setActive(false);
    }
    void an_empty_shared_group_says_empty()
    {
        m_s->knob({{u"set"_s, QJsonObject{{u"shared"_s, QJsonArray()}, {u"agents"_s, QJsonArray()},
                                          {u"projects"_s, QJsonObject{{u"items"_s, QJsonArray()}}},
                                          {u"locations"_s, QJsonArray()}}}});
        QCOMPARE(m_p->state(), u"loading"_s);
        QVERIFY(load());
        QVERIFY(waitFor([&] { return groupState(u"shared"_s) == u"empty"_s; }));
        QCOMPARE(m_p->state(), u"ready"_s);
        QVERIFY(row(u"pictures"_s).isEmpty()); // only when the controller has that folder
        QVERIFY(row(u"bin:photos"_s).isEmpty());
    }
    void changes_show_while_open()
    {
        m_p->setRefreshMs(100);
        QVERIFY(load());
        QVERIFY(waitFor([&] { return !ids(u"devices"_s).isEmpty(); }));
        m_s->knob({{u"set"_s, QJsonObject{{u"workers"_s, QJsonArray{QJsonObject{{u"name"_s, u"newbox"_s},
                                                                                {u"status"_s, u"online"_s}}}}}}});
        QVERIFY(waitFor([&] {
            return ids(u"devices"_s).contains(u"device:worker:newbox:aaaa"_s)
                   && !ids(u"devices"_s).contains(u"device:worker:attic:aaaa"_s);
        }));
    }
    void a_late_answer_of_an_earlier_asking_is_dropped()
    {
        QVERIFY(load());
        QVERIFY(waitFor([&] { return !row(u"shared:Family"_s).isEmpty(); }));
        m_s->knob({{u"hold"_s, QJsonObject{{u"path"_s, u"/api/shared-folders"_s}, {u"ms"_s, 600}}}});
        const int before = m_s->asked().count(u"GET /api/shared-folders"_s);
        m_p->refresh(); // held back, still saying Family
        QVERIFY(waitFor([&] { return m_s->asked().count(u"GET /api/shared-folders"_s) > before; }));
        const QJsonArray now{QJsonObject{{u"name"_s, u"Garden"_s}}};
        m_s->knob({{u"set"_s, QJsonObject{{u"shared"_s, now}}}});
        m_p->refresh();
        QVERIFY(waitFor([&] { return !row(u"shared:Garden"_s).isEmpty(); }));
        QTest::qWait(900);
        QVERIFY(row(u"shared:Family"_s).isEmpty());
        QVERIFY(!row(u"shared:Garden"_s).isEmpty());
    }
};

FILES_TEST_MAIN(TstFilesPlaces)
#include "tst_files_places.moc"

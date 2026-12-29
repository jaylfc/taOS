// SPDX-License-Identifier: AGPL-3.0-or-later
// The Routines engine against the fake controller: what it says about each
// routine, and what each change does and does not send.
#include <QDateTime>
#include <QTimeZone>

#include "apphost.h"
#include "routinesengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::RoutinesEngine;

class TstRoutinesEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    std::unique_ptr<AppHost> m_host;
    std::unique_ptr<RoutinesEngine> m_engine;

    void open(const QJsonObject &config = {})
    {
        m_engine.reset();
        m_host.reset();
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = std::make_unique<AppHost>(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.routines"_s);
        QVERIFY(m_host->waitSignedIn());
        m_engine = std::make_unique<RoutinesEngine>();
        m_engine->setUtcOffset(0);
        m_engine->setSession(&m_host->session());
        m_engine->setRunning(true);
    }
    void openLoaded(const QJsonObject &config = {})
    {
        open(config);
        QVERIFY(waitFor([this] { return m_engine->loaded() && !m_engine->loading() && !m_engine->agents().isEmpty(); }));
    }
    QJsonArray rows() { return QJsonDocument::fromJson(m_fake->get("/__fake/rows")).array(); }
    QJsonObject stored(const QString &name)
    {
        for (const QJsonValue &v : rows())
            if (v.toObject().value(u"name"_s).toString() == name)
                return v.toObject();
        return {};
    }
    QStringList changes()
    {
        QStringList out;
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/calls")).array())
            if (!v.toString().startsWith(u"GET "_s))
                out << v.toString();
        return out;
    }
    bool run(const std::function<void()> &change)
    {
        QSignalSpy spy(m_engine.get(), &RoutinesEngine::done);
        change();
        if (!waitFor([&] { return !spy.isEmpty(); }, 15000))
            return false;
        const bool ok = spy.first().at(1).toBool();
        waitFor([this] { return !m_engine->loading(); });
        return ok;
    }
    QStringList names(int group)
    {
        QStringList out;
        for (const QVariant &v : m_engine->groups().value(group).toMap().value(u"rows"_s).toList())
            out << v.toMap().value(u"name"_s).toString();
        return out;
    }
    static QVariantMap fields(const QString &name, const QString &schedule = u"0 8 * * *"_s,
                              const QString &command = u"create_backup"_s)
    {
        return {{u"name"_s, name}, {u"schedule"_s, schedule}, {u"command"_s, command}};
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        m_engine.reset();
        m_host.reset();
        delete m_fake;
    }

    void the_list_is_grouped_ordered_and_worded()
    {
        openLoaded();
        QCOMPARE(m_engine->groups().size(), 2);
        QCOMPARE(m_engine->groups().at(0).toMap().value(u"title"_s).toString(), u"Next"_s);
        QCOMPARE(m_engine->groups().at(1).toMap().value(u"title"_s).toString(), u"Switched off"_s);
        QCOMPARE(names(1), QStringList{u"Old clean up"_s});
        // soonest first: the order of the next times, not of the names
        qint64 before = 0;
        for (const QVariant &v : m_engine->groups().at(0).toMap().value(u"rows"_s).toList()) {
            const qint64 at = v.toMap().value(u"nextAt"_s).toLongLong();
            QVERIFY(at >= before && at > 0);
            before = at;
        }
        const QVariantMap brief = m_engine->row(2);
        QCOMPARE(brief.value(u"agent"_s).toString(), u"Mira"_s);
        QCOMPARE(brief.value(u"words"_s).toString(), u"Every weekday at 08:00"_s);
        QCOMPARE(m_engine->row(1).value(u"agent"_s).toString(), QString());
        QCOMPARE(m_engine->row(3).value(u"lastText"_s).toString(), u"Never"_s);
        QCOMPARE(m_engine->row(5).value(u"nextText"_s).toString(), u"Switched off"_s);
        m_engine->setQuery(u"mira"_s); // the agent's name is searched too
        QCOMPARE(names(0), QStringList{u"Morning brief"_s});
        QCOMPARE(m_engine->groups().size(), 1);
    }

    void times_are_worded_against_the_clock_and_the_zone()
    {
        openLoaded();
        const qint64 now = QDateTime(QDate(2026, 12, 28), QTime(10, 0), QTimeZone::UTC).toSecsSinceEpoch();
        m_engine->setNow(now);
        QCOMPARE(m_engine->row(2).value(u"nextText"_s).toString(), u"Tomorrow at 08:00"_s);
        QCOMPARE(m_engine->row(4).value(u"nextText"_s).toString(), u"Today at 10:15"_s);
        QCOMPARE(m_engine->row(5).value(u"nextText"_s).toString(), u"Switched off"_s);
        m_engine->setUtcOffset(120);
        QCOMPARE(m_engine->row(2).value(u"words"_s).toString(), u"Every weekday at 10:00"_s);
        QCOMPARE(m_engine->row(2).value(u"nextText"_s).toString(), u"Tomorrow at 10:00"_s);
    }

    void a_schedule_that_cannot_be_read_says_so()
    {
        openLoaded();
        m_fake->config({{u"seed"_s, u"empty"_s}});
        QVERIFY(m_fake->post("/__fake/config", {}).size() > 0);
        QVERIFY(run([&] { m_engine->create(fields(u"x"_s)); }));
        // stored by something else: the controller takes any text
        const int id = int(stored(u"x"_s).value(u"id"_s).toInt());
        QVERIFY(id > 0);
        QVERIFY(m_engine->describe(u"whenever"_s).value(u"problem"_s).toString().size() > 0);
        QVERIFY(!m_engine->describe(u"whenever"_s).value(u"ok"_s).toBool());
        QVERIFY(!m_engine->describe(u"0 0 31 2 *"_s).value(u"ok"_s).toBool()); // never comes
        QVERIFY(m_engine->describe(u"0 9 * * *"_s).value(u"ok"_s).toBool());
    }

    void create_sends_what_was_asked_and_opens_it()
    {
        openLoaded();
        QVariantMap f = fields(u" Tidy "_s);
        f.insert(u"agent"_s, u"scout"_s);
        f.insert(u"description"_s, u"why"_s);
        QVERIFY(run([&] { m_engine->create(f); }));
        QCOMPARE(changes(), QStringList{u"POST /api/tasks"_s});
        const QJsonObject row = stored(u"Tidy"_s);
        QCOMPARE(row.value(u"agent_name"_s).toString(), u"scout"_s);
        QCOMPARE(row.value(u"description"_s).toString(), u"why"_s);
        QCOMPARE(m_engine->selected(), row.value(u"id"_s).toInt());
        QCOMPARE(m_engine->current().value(u"name"_s).toString(), u"Tidy"_s);
        QVERIFY(!m_engine->notice().isEmpty());
    }

    void nothing_is_sent_without_a_name_a_command_and_a_real_schedule()
    {
        openLoaded();
        for (const QVariantMap &f : {fields(u" "_s), fields(u"a"_s, u"soon"_s), fields(u"a"_s, u"0 8 * * *"_s, u""_s)}) {
            QVERIFY(!run([&] { m_engine->create(f); }));
            QVERIFY(!m_engine->actionError().isEmpty());
        }
        QVERIFY(!run([&] { m_engine->update(2, fields(u"a"_s, u"99 * * * *"_s)); }));
        QCOMPARE(changes(), QStringList());
    }

    void update_keeps_the_agent_and_can_clear_the_description()
    {
        openLoaded();
        QVariantMap f = fields(u"Morning brief"_s, u"30 7 * * *"_s, u"summarize"_s);
        f.insert(u"description"_s, QString());
        f.insert(u"agent"_s, u"pip"_s); // the route takes none: never sent
        QVERIFY(run([&] { m_engine->update(2, f); }));
        QCOMPARE(changes(), QStringList{u"PUT /api/tasks/2"_s});
        const QJsonObject row = stored(u"Morning brief"_s);
        QCOMPARE(row.value(u"agent_name"_s).toString(), u"mira"_s);
        QCOMPARE(row.value(u"schedule"_s).toString(), u"30 7 * * *"_s);
        QCOMPARE(row.value(u"description"_s).toString(), QString());
    }

    void the_switch_sets_a_state_and_never_toggles()
    {
        openLoaded();
        QVERIFY(run([&] { m_engine->setEnabled(2, false); }));
        QVERIFY(run([&] { m_engine->setEnabled(2, false); }));
        QCOMPARE(stored(u"Morning brief"_s).value(u"enabled"_s).toBool(), false);
        QCOMPARE(changes(), (QStringList{u"PUT /api/tasks/2"_s, u"PUT /api/tasks/2"_s}));
        QVERIFY(names(1).contains(u"Morning brief"_s));
    }

    void delete_removes_that_one_and_a_gone_one_is_said()
    {
        openLoaded();
        m_engine->select(5);
        QVERIFY(run([&] { m_engine->remove(5); }));
        QCOMPARE(m_engine->selected(), 0);
        QCOMPARE(rows().size(), 4);
        QVERIFY(!run([&] { m_engine->remove(5); }));
        QCOMPARE(m_engine->actionError(), u"That routine no longer exists."_s);
    }

    void a_preset_names_what_it_adds_and_what_is_there_already()
    {
        openLoaded();
        m_engine->loadPresets();
        QVERIFY(waitFor([&] { return m_engine->presetsLoaded(); }));
        QCOMPARE(m_engine->presets().size(), 2);
        const QVariantMap daily = m_engine->presets().at(0).toMap();
        QCOMPARE(daily.value(u"tasks"_s).toList().size(), 2);
        QCOMPARE(daily.value(u"tasks"_s).toList().at(0).toMap().value(u"words"_s).toString(), u"Every day at 02:00"_s);
        QCOMPARE(daily.value(u"exists"_s).toInt(), 0);
        QVERIFY(run([&] { m_engine->applyPreset(1, u"mira"_s); }));
        QCOMPARE(changes(), QStringList{u"POST /api/tasks/presets/1/apply"_s});
        QCOMPARE(m_engine->count(), 7);
        QCOMPARE(m_engine->presets().at(0).toMap().value(u"exists"_s).toInt(), 2);
        QVERIFY(!run([&] { m_engine->applyPreset(1, QString()); }));
    }

    void a_member_is_told_and_changes_nothing()
    {
        open({{u"member"_s, true}});
        QVERIFY(waitFor([this] { return m_engine->forbidden() && !m_engine->loading(); }));
        QVERIFY(!m_engine->loaded());
        QCOMPARE(m_engine->count(), 0);
        QVERIFY(m_engine->errorText().isEmpty()); // not an error: a fact about who may
        m_engine->create(fields(u"x"_s));
        m_engine->remove(1);
        QTest::qWait(200);
        QCOMPARE(changes(), QStringList());
        QVERIFY(m_engine->busy().isEmpty());
    }

    void a_refused_change_says_so_in_our_words()
    {
        openLoaded();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/tasks"_s}, {u"method"_s, u"DELETE"_s},
                                                {u"status"_s, 403}, {u"message"_s, u"SERVER-WORDS"_s}}}});
        QVERIFY(!run([&] { m_engine->remove(1); }));
        QCOMPARE(m_engine->actionError(), u"Only an administrator can change routines."_s);
        QCOMPARE(rows().size(), 5);
    }

    void a_failed_read_keeps_the_last_list_and_hides_the_servers_words()
    {
        openLoaded();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/tasks"_s}, {u"status"_s, 500},
                                                {u"message"_s, u"SERVER-WORDS"_s}, {u"times"_s, 99}}}});
        m_engine->refresh();
        QVERIFY(waitFor([this] { return !m_engine->errorText().isEmpty(); }));
        QVERIFY(!m_engine->errorText().contains(u"SERVER-WORDS"_s));
        QCOMPARE(m_engine->count(), 5);
    }

    void a_change_with_no_answer_is_not_called_a_failure_to_add()
    {
        openLoaded();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/tasks"_s}, {u"method"_s, u"POST"_s},
                                                {u"status"_s, 502}, {u"message"_s, u"SERVER-WORDS"_s}}}});
        QVERIFY(!run([&] { m_engine->create(fields(u"x"_s)); }));
        QVERIFY(m_engine->actionError().contains(u"may"_s));
        QVERIFY(!m_engine->actionError().contains(u"SERVER-WORDS"_s));
    }
};

QTEST_MAIN(TstRoutinesEngine)
#include "tst_routines_engine.moc"

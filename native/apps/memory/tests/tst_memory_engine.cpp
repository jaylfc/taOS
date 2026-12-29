// SPDX-License-Identifier: AGPL-3.0-or-later
// The Memory engine against the fake controller: what it says, what each change
// sends and what it never sends.
#include "apphost.h"
#include "memoryengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::MemoryEngine;

namespace {
const QString SECRET = u"sk-test-NOT-A-KEY-memory-7781"_s;
QString json(const QVariant &v)
{
    return QString::fromUtf8(QJsonDocument::fromVariant(v).toJson(QJsonDocument::Compact));
}
QVariantMap byId(const QVariantList &list, const QString &id, const QString &key = u"id"_s)
{
    for (const QVariant &v : list)
        if (v.toMap().value(key).toString() == id)
            return v.toMap();
    return {};
}
} // namespace

class TstMemoryEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    std::unique_ptr<AppHost> m_host;
    std::unique_ptr<MemoryEngine> m_engine;

    void open(const QJsonObject &config = {}, const QString &seed = u"design"_s)
    {
        m_engine.reset();
        m_host.reset();
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, seed}, {u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = std::make_unique<AppHost>(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.memory"_s);
        QVERIFY(m_host->waitSignedIn());
        m_engine = std::make_unique<MemoryEngine>();
        m_engine->setSession(&m_host->session());
        m_engine->setRunning(true);
        QVERIFY(waitFor([this] { return !m_engine->loading(); }));
    }
    QJsonObject stats() { return QJsonDocument::fromJson(m_fake->get("/__fake/stats")).object(); }
    QJsonObject memory() { return stats().value(u"memory"_s).toObject(); }
    QStringList calls()
    {
        QStringList out;
        for (const QJsonValue &v : stats().value(u"memory_calls"_s).toArray())
            out << v.toString();
        return out;
    }
    QStringList changes()
    {
        QStringList out = calls();
        out.removeIf([](const QString &c) { return c.startsWith(u"GET "_s); });
        return out;
    }
    bool run(const std::function<void()> &change)
    {
        QSignalSpy spy(m_engine.get(), &MemoryEngine::done);
        change();
        if (!waitFor([&] { return !spy.isEmpty(); }, 15000))
            return false;
        const bool ok = spy.first().at(1).toBool();
        waitFor([this] { return !m_engine->loading(); });
        return ok;
    }
    QString yesterday() { return QDateTime::currentDateTimeUtc().date().addDays(-1).toString(Qt::ISODate); }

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

    void a_working_memory_says_so_and_never_turns_unknown_into_zero()
    {
        open();
        const QVariantMap o = m_engine->overview();
        QCOMPARE(o.value(u"verdict"_s).toString(), u"ok"_s);
        const QVariantList figures = o.value(u"figures"_s).toList();
        QCOMPARE(byId(figures, u"events"_s).value(u"value"_s).toString(), u"12,480"_s);
        QCOMPARE(byId(figures, u"sessions"_s).value(u"value"_s).toString(), u"326"_s);
        QCOMPARE(byId(figures, u"facts"_s).value(u"value"_s).toString(), u"612"_s);
        QCOMPARE(byId(figures, u"index"_s).value(u"value"_s).toString(), u"Not reported"_s);
        QCOMPARE(byId(figures, u"summaries"_s).value(u"value"_s).toString(), u"Not reported"_s);
        QVERIFY(o.value(u"attention"_s).toList().isEmpty());
        QCOMPARE(m_engine->pages().size(), 5);
    }

    void trouble_is_listed()
    {
        open({{u"memory"_s, QJsonObject{{u"reachable"_s, false}}}});
        const QVariantMap o = m_engine->overview();
        QCOMPARE(o.value(u"verdict"_s).toString(), u"attention"_s);
        QVERIFY(!byId(o.value(u"attention"_s).toList(), u"service"_s).isEmpty());
    }

    void an_empty_controller_is_not_trouble()
    {
        open({}, u"empty"_s);
        QCOMPARE(m_engine->overview().value(u"verdict"_s).toString(), u"ok"_s);
        QCOMPARE(byId(m_engine->overview().value(u"figures"_s).toList(), u"events"_s).value(u"value"_s).toString(), u"0"_s);
    }

    void a_failed_read_keeps_the_last_answer()
    {
        open();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/memory/stats"_s}, {u"status"_s, 500},
                                                  {u"message"_s, u"disk /srv/private"_s}, {u"times"_s, 99}}}});
        m_engine->refresh();
        QVERIFY(waitFor([&] { return !m_engine->loading(); }));
        const QVariantMap o = m_engine->overview();
        QCOMPARE(byId(o.value(u"figures"_s).toList(), u"events"_s).value(u"value"_s).toString(), u"12,480"_s);
        QVERIFY(!byId(o.value(u"attention"_s).toList(), u"stats"_s).isEmpty());
        QVERIFY(!json(o).contains(u"/srv/private"_s));
    }

    void pages_the_service_lacks_are_hidden()
    {
        open({{u"memory"_s, QJsonObject{{u"caps"_s, QJsonObject{{u"name"_s, u"other"_s}, {u"version"_s, u"1"_s},
                                                                  {u"capabilities"_s, QJsonArray{u"kg"_s}}}}}}});
        QStringList ids;
        for (const QVariant &p : m_engine->pages())
            ids << p.toMap().value(u"id"_s).toString();
        QCOMPARE(ids, (QStringList{u"overview"_s, u"agents"_s, u"settings"_s}));
    }

    void a_day_is_listed_searched_and_read()
    {
        open();
        m_engine->showDay(yesterday());
        QVERIFY(waitFor([&] { return m_engine->sessionsView().value(u"rows"_s).toList().size() == 3; }));
        const QVariantMap first = m_engine->sessionsView().value(u"rows"_s).toList().first().toMap();
        QCOMPARE(first.value(u"title"_s).toString(), u"Backup plan for the studio"_s);
        QVERIFY(first.value(u"when"_s).toString().startsWith(u"09:05 to 09:47"_s));
        QVERIFY(!json(m_engine->sessionsView()).contains(u"fake-private"_s));
        m_engine->search(u"printer"_s);
        QVERIFY(waitFor([&] { return m_engine->sessionsView().value(u"rows"_s).toList().size() == 1; }));
        m_engine->openSession(42);
        QVERIFY(waitFor([&] { return !m_engine->reader().value(u"events"_s).toList().isEmpty(); }));
        QCOMPARE(m_engine->reader().value(u"events"_s).toList().at(1).toMap().value(u"who"_s).toString(), u"Mira"_s);
        m_engine->clearSearch();
        QCOMPARE(m_engine->sessionsView().value(u"rows"_s).toList().size(), 3);
    }

    void a_secret_in_a_record_never_reaches_the_window()
    {
        const QJsonObject data{{u"content"_s, u"the key is "_s + SECRET + u" and password: hunter9"_s}};
        const QByteArray line = QJsonDocument(QJsonObject{{u"event_type"_s, u"conversation"_s}, {u"data"_s, data}})
                                    .toJson(QJsonDocument::Compact);
        open({{u"memory"_s, QJsonObject{{u"lines"_s, QJsonArray{QString::fromUtf8(line)}}}}});
        m_engine->openSession(41);
        QVERIFY(waitFor([&] { return !m_engine->reader().value(u"events"_s).toList().isEmpty(); }));
        const QString all = json(m_engine->reader());
        QVERIFY2(!all.contains(SECRET), "a key reached the window");
        QVERIFY2(!all.contains(u"hunter9"_s), "a password reached the window");
    }

    void a_range_sends_today_when_the_end_is_empty_and_says_what_happened()
    {
        open();
        const QString from = QDateTime::currentDateTimeUtc().date().addDays(-3).toString(Qt::ISODate);
        QVERIFY(run([&] { m_engine->sortRange(from, QString()); }));
        QCOMPARE(changes(), (QStringList{u"POST /api/memory/catalog/index"_s}));
        const QVariantMap r = m_engine->sorting().value(u"runs"_s).toList().first().toMap();
        QCOMPARE(r.value(u"state"_s).toString(), u"done"_s);
        QVERIFY2(r.value(u"detail"_s).toString().startsWith(u"4 days, 5 sessions"_s),
                 qPrintable(r.value(u"detail"_s).toString()));
        QVERIFY(r.value(u"detail"_s).toString().contains(u"1 with nothing kept"_s));
    }

    void a_failed_step_is_never_shown_as_a_success()
    {
        const QJsonObject day{{u"date"_s, u"2026-12-27"_s},
                              {u"split"_s, QJsonObject{{u"sessions_created"_s, 2}}},
                              {u"enrich"_s, QJsonObject{{u"errors"_s, QJsonArray{QJsonObject{{u"error"_s, u"x /srv/private"_s}}}}}}};
        open({{u"memory"_s, QJsonObject{{u"index"_s, day}}}});
        QVERIFY(!run([&] { m_engine->sortYesterday(); }));
        const QVariantMap r = m_engine->sorting().value(u"runs"_s).toList().first().toMap();
        QCOMPARE(r.value(u"state"_s).toString(), u"failed"_s);
        QVERIFY(!json(m_engine->sorting()).contains(u"/srv/private"_s));
    }

    void rebuild_uses_the_rebuild_route()
    {
        open();
        QVERIFY(run([&] { m_engine->rebuild(); }));
        QCOMPARE(changes(), (QStringList{u"POST /api/memory/catalog/rebuild"_s}));
    }

    void a_bad_date_sends_nothing()
    {
        open();
        m_engine->sortDay(u"28.12.2026"_s);
        m_engine->sortRange(yesterday(), u"2020-01-01"_s);
        QVERIFY(!m_engine->actionError().isEmpty());
        QVERIFY(changes().isEmpty());
    }

    void agent_settings_are_merged_and_never_saved_over_an_unread_one()
    {
        open({{u"memory"_s, QJsonObject{{u"agent_configs"_s, QJsonObject{{u"mira"_s,
              QJsonObject{{u"strategy"_s, u"fast"_s}, {u"layers"_s, QJsonArray{u"kg"_s}}, {u"keep"_s, 3}}}}}}}});
        m_engine->chooseAgent(u"mira"_s);
        QVERIFY(waitFor([&] { return m_engine->agent().value(u"loaded"_s).toBool(); }));
        QVERIFY(run([&] { m_engine->setLayer(u"mira"_s, u"vector"_s, true); }));
        const QJsonObject saved = memory().value(u"agent_configs"_s).toObject().value(u"mira"_s).toObject();
        QCOMPARE(saved.value(u"keep"_s).toInt(), 3);
        QCOMPARE(saved.value(u"layers"_s).toArray(), (QJsonArray{u"vector"_s, u"kg"_s}));
        QCOMPARE(saved.value(u"strategy"_s).toString(), u"fast"_s);
    }

    void an_unread_agent_is_not_saved()
    {
        open({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/agents/pip/memory-config"_s}, {u"method"_s, u"GET"_s},
                                        {u"status"_s, 500}, {u"times"_s, 99}}}});
        m_engine->chooseAgent(u"pip"_s);
        QVERIFY(waitFor([&] { return !m_engine->agent().value(u"error"_s).toString().isEmpty(); }));
        m_engine->setStrategy(u"pip"_s, u"fast"_s);
        m_engine->setLayer(u"pip"_s, u"kg"_s, true);
        QTest::qWait(300);
        QVERIFY(changes().isEmpty());
    }

    void only_changed_settings_are_sent_and_bad_numbers_are_not()
    {
        open();
        m_engine->edit(u"retention_hot_threshold"_s, u"7"_s);
        QVERIFY(!m_engine->form().value(u"canSave"_s).toBool());
        m_engine->saveSettings();
        m_engine->edit(u"retention_hot_threshold"_s, u"0.9"_s);
        // somebody else changes another setting meanwhile: a save must not undo it
        QJsonObject others = memory().value(u"settings"_s).toObject();
        others.insert(u"retention_warm_threshold"_s, 0.6);
        m_fake->config({{u"memory"_s, QJsonObject{{u"settings"_s, others}}}});
        QVERIFY(run([&] { m_engine->saveSettings(); }));
        QCOMPARE(changes(), (QStringList{u"PUT /api/memory/settings"_s}));
        QCOMPARE(memory().value(u"settings"_s).toObject().value(u"retention_hot_threshold"_s).toDouble(), 0.9);
        QCOMPARE(memory().value(u"settings"_s).toObject().value(u"retention_warm_threshold"_s).toDouble(), 0.6);
        QVERIFY(!m_engine->form().value(u"dirty"_s).toBool());
        const QVariantMap f = byId(m_engine->form().value(u"fields"_s).toList(), u"processing_schedule"_s, u"key"_s);
        QCOMPARE(f.value(u"title"_s).toString(), u"Processing schedule"_s);
        QCOMPARE(f.value(u"hint"_s).toString(), u"Every day at 02:00"_s);
    }

    void a_setting_about_secrets_is_still_shown()
    {
        open();
        const QVariantMap f = byId(m_engine->form().value(u"fields"_s).toList(), u"secret_filter_mode"_s, u"key"_s);
        QCOMPARE(f.value(u"secret"_s).toBool(), false);
        QCOMPARE(f.value(u"value"_s).toString(), u"redact"_s);
    }

    void the_controllers_error_text_is_never_shown()
    {
        open({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/"_s}, {u"method"_s, u"GET"_s}, {u"status"_s, 500},
                                       {u"message"_s, u"no such file /srv/private/kg.db"_s}, {u"times"_s, 99}}}});
        m_engine->showDay(yesterday());
        m_engine->chooseAgent(u"mira"_s);
        QVERIFY(waitFor([this] { return !m_engine->sessionsView().value(u"error"_s).toString().isEmpty()
                                        && !m_engine->agent().value(u"error"_s).toString().isEmpty(); }));
        const QString all = json(m_engine->overview()) + json(m_engine->sessionsView()) + json(m_engine->form())
                            + json(m_engine->agents()) + json(m_engine->agent()) + json(m_engine->service())
                            + json(m_engine->modelView());
        QVERIFY2(!all.contains(u"/srv/private"_s), "the server's words reached the window");
    }

    void a_secret_in_a_title_is_in_no_row_and_no_log_line()
    {
        static QStringList logged;
        logged.clear();
        const auto previous = qInstallMessageHandler(
            [](QtMsgType, const QMessageLogContext &, const QString &text) { logged << text; });
        const QJsonObject s{{u"id"_s, 41}, {u"date"_s, yesterday()}, {u"topic"_s, u"key "_s + SECRET},
                            {u"description"_s, u"password: "_s + SECRET}, {u"start_str"_s, u"09:05"_s},
                            {u"end_str"_s, u"09:47"_s},
                            {u"start_time"_s, 1.0}};
        open({{u"memory"_s, QJsonObject{{u"sessions"_s, QJsonArray{s}}}}});
        m_engine->showDay(yesterday());
        const bool day = waitFor([this] { return !m_engine->sessionsView().value(u"rows"_s).toList().isEmpty(); });
        const QString dayRows = json(m_engine->sessionsView().value(u"rows"_s));
        m_engine->search(u"key"_s);
        const bool found = waitFor([this] { return m_engine->sessionsView().value(u"loaded"_s).toBool(); });
        const QString foundRows = json(m_engine->sessionsView().value(u"rows"_s));
        qInstallMessageHandler(previous);
        QVERIFY(day && found);
        for (const QString &rows : {dayRows, foundRows}) {
            QVERIFY(rows.contains(u"[hidden]"_s));
            QVERIFY2(!rows.contains(SECRET), "a secret reached a list row");
        }
        const QString log = logged.join(u'\n');
        QVERIFY2(!log.contains(SECRET) && !log.contains(u"hunter2-secret-pw"_s), "a secret reached the log");
    }

    void an_agent_keeps_its_own_colour()
    {
        open();
        const QVariantMap mira = byId(m_engine->agents().value(u"rows"_s).toList(), u"mira"_s, u"name"_s);
        QCOMPARE(mira.value(u"color"_s).toString(), u"#1F6FE0"_s);
    }

    void a_service_elsewhere_is_named_but_never_by_address()
    {
        const auto where = [this](const QString &url) {
            open({{u"memory"_s, QJsonObject{{u"url"_s, url}}}});
            return m_engine->service().value(u"where"_s).toString();
        };
        QCOMPARE(where(u"http://studio-box:7900"_s), u"On studio-box"_s);
        QCOMPARE(where(u"http://192.0.2.7:7900"_s), u"On another computer"_s);
        QCOMPARE(where(u"http://[2001:db8::7]:7900"_s), u"On another computer"_s);
    }

    void a_secret_setting_is_never_shown()
    {
        QJsonObject props{{u"store_token"_s, QJsonObject{{u"type"_s, u"string"_s}}}};
        open({{u"memory"_s, QJsonObject{{u"schema"_s, QJsonObject{{u"properties"_s, props}}},
                                          {u"settings"_s, QJsonObject{{u"store_token"_s, SECRET}}}}}});
        QVERIFY2(!json(m_engine->form()).contains(SECRET), "a secret reached the form");
    }

    void the_model_and_the_service_address()
    {
        open();
        QCOMPARE(m_engine->modelView().value(u"name"_s).toString(), u"Built-in default"_s);
        m_engine->loadModelChoices();
        QVERIFY(waitFor([&] { return m_engine->modelView().value(u"choices"_s).toList().size() == 4; }));
        QVERIFY(run([&] { m_engine->setModel(u"phi4"_s); }));
        QCOMPARE(m_engine->modelView().value(u"name"_s).toString(), u"phi4"_s);
        QVERIFY(run([&] { m_engine->useBuiltInModel(); }));
        QCOMPARE(m_engine->service().value(u"where"_s).toString(), u"On this controller"_s);
        QVERIFY(run([&] { m_engine->connectService(u"http://nowhere-box:7900"_s); }));
        QCOMPARE(m_engine->service().value(u"where"_s).toString(), u"On nowhere-box"_s);
        QVERIFY(!m_engine->notice().isEmpty());
        QVERIFY2(!json(m_engine->service()).contains(u"http://"_s) && !json(m_engine->service()).contains(u"7900"_s),
                 "the address is shown on the card");
        QVERIFY(run([&] { m_engine->useLocalService(); }));
        QCOMPARE(memory().value(u"url"_s).toString(), u"http://localhost:7900"_s);
    }

    void a_member_reads_sessions_and_changes_nothing()
    {
        open({{u"member"_s, true}});
        QVERIFY(!m_engine->admin());
        m_engine->showDay(yesterday());
        QVERIFY(waitFor([&] { return m_engine->sessionsView().value(u"rows"_s).toList().size() == 3; }));
        QCOMPARE(m_engine->overview().value(u"verdict"_s).toString(), u"limited"_s);
        m_engine->rebuild();
        m_engine->sortYesterday();
        m_engine->setStrategy(u"mira"_s, u"fast"_s);
        m_engine->saveSettings();
        m_engine->setModel(u"phi4"_s);
        m_engine->connectService(u"http://other:7900"_s);
        QTest::qWait(300);
        QVERIFY(changes().isEmpty());
        for (const QString &c : calls()) // the admin reads are not even asked
            QVERIFY2(c.contains(u"/catalog/"_s) || c == u"GET /api/memory/model"_s, qPrintable(c));
    }

    void a_refused_change_makes_the_window_read_only()
    {
        open();
        m_fake->config({{u"member"_s, true}});
        QVERIFY(!run([&] { m_engine->setModel(u"phi4"_s); })); // a route that does check
        QVERIFY(!m_engine->admin());
    }
};

QTEST_MAIN(TstMemoryEngine)
#include "tst_memory_engine.moc"

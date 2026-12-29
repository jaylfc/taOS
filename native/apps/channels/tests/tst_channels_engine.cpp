// SPDX-License-Identifier: AGPL-3.0-or-later
// The Channels engine against the fake controller: what it says about each
// channel, what each change sends, and that no token comes back out of it.
// Checks that involve a token use QVERIFY, so a failure never prints it.
#include <QJsonDocument>

#include "apphost.h"
#include "channelsengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::ChannelsEngine;

namespace {
const QString TOKEN = u"tok-NOT-A-TOKEN-5e1b77"_s;
const QString LEAKED = u"raw-NOT-A-TOKEN-91aa"_s;
const QString HOOKKEY = u"hook-NOT-A-KEY-33"_s;
QStringList g_log;
void capture(QtMsgType, const QMessageLogContext &, const QString &m) { g_log << m; }
} // namespace

class TstChannelsEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    std::unique_ptr<AppHost> m_host;
    std::unique_ptr<ChannelsEngine> m_engine;

    void open(const QJsonObject &config = {})
    {
        m_engine.reset();
        m_host.reset();
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = std::make_unique<AppHost>(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.channels"_s);
        QVERIFY(m_host->waitSignedIn());
        m_engine = std::make_unique<ChannelsEngine>();
        m_engine->setSession(&m_host->session());
        m_engine->setRunning(true);
    }
    void openLoaded(const QJsonObject &config = {})
    {
        open(config);
        QVERIFY(waitFor([this] { return m_engine->loaded() && !m_engine->loading() && !m_engine->agents().isEmpty(); }));
        m_engine->loadForm();
        QVERIFY(waitFor([this] { return m_engine->formReady(); }));
    }
    QJsonArray get(const char *path) { return QJsonDocument::fromJson(m_fake->get(path)).array(); }
    QJsonObject stored(const QString &agent, const QString &type)
    {
        for (const QJsonValue &v : get("/__fake/rows")) {
            const QJsonObject o = v.toObject();
            if (o.value(u"agent_name"_s) == agent && o.value(u"type"_s) == type)
                return o;
        }
        return {};
    }
    QStringList changes()
    {
        QStringList out;
        for (const QJsonValue &v : get("/__fake/calls"))
            if (!v.toString().startsWith(u"GET "_s))
                out << v.toString();
        return out;
    }
    bool run(const std::function<void()> &change)
    {
        QSignalSpy spy(m_engine.get(), &ChannelsEngine::done);
        change();
        if (!waitFor([&] { return !spy.isEmpty(); }, 15000))
            return false;
        const bool ok = spy.first().at(1).toBool();
        waitFor([this] { return !m_engine->loading(); });
        return ok;
    }
    /// Everything the window can read from the engine, as one text.
    QString window()
    {
        QVariantList all{m_engine->groups(), m_engine->current(), m_engine->kinds(), m_engine->agents(),
                         m_engine->errorText(), m_engine->actionError(), m_engine->notice()};
        for (const QVariant &k : m_engine->kinds())
            for (int id = 0; id <= 9; ++id)
                all << QVariant(m_engine->form(k.toMap().value(u"id"_s).toString(), id));
        for (int id = 0; id <= 9; ++id)
            all << QVariant(m_engine->row(id));
        return QString::fromUtf8(QJsonDocument::fromVariant(all).toJson());
    }
    QVariantMap field(const QString &kind, int id, const QString &name)
    {
        for (const QVariant &v : m_engine->form(kind, id))
            if (v.toMap().value(u"name"_s) == name)
                return v.toMap();
        return {};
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

    void channels_are_grouped_by_agent_with_their_state_in_words()
    {
        openLoaded();
        const QVariantList g = m_engine->groups();
        QCOMPARE(g.size(), 2);
        QCOMPARE(g.at(0).toMap().value(u"title"_s).toString(), u"Mira"_s);
        QCOMPARE(g.at(1).toMap().value(u"title"_s).toString(), u"Scout"_s);
        QCOMPARE(m_engine->row(1).value(u"kind"_s).toString(), u"Telegram"_s);
        const QStringList want[] = {{u"on"_s, u"On"_s}, {u"off"_s, u"Off"_s},
                                    {u"unknown"_s, u"Not known"_s}, // a webhook starts with its first message
                                    {u"attention"_s, u"Needs attention: not running"_s}};
        for (int id = 1; id <= 4; ++id)
            QCOMPARE((QStringList{m_engine->row(id).value(u"stateKey"_s).toString(),
                                  m_engine->row(id).value(u"state"_s).toString()}), want[id - 1]);
    }

    void a_page_shows_the_values_that_cannot_be_secrets()
    {
        openLoaded();
        m_engine->select(2);
        QStringList says;
        for (const QVariant &v : m_engine->current().value(u"fields"_s).toList())
            says << v.toMap().value(u"text"_s).toString();
        QCOMPARE(says, (QStringList{u"smtp.example.com"_s, u"587"_s, u"imap.example.com"_s,
                                    u"Saved secret mail-mira"_s}));
    }

    void a_state_the_controller_does_not_give_is_not_known()
    {
        openLoaded({{u"live"_s, QJsonValue()}});
        QCOMPARE(m_engine->row(1).value(u"stateKey"_s).toString(), u"unknown"_s);
        QCOMPARE(m_engine->row(4).value(u"stateKey"_s).toString(), u"unknown"_s);
        QCOMPARE(m_engine->row(2).value(u"stateKey"_s).toString(), u"off"_s);
    }

    void a_channel_switched_off_that_still_runs_needs_attention()
    {
        openLoaded({{u"live"_s, QJsonObject{{u"email:mira"_s, QJsonObject{{u"platform"_s, u"email"_s},
                                                                          {u"agent"_s, u"mira"_s}}}}}});
        QCOMPARE(m_engine->row(2).value(u"stateKey"_s).toString(), u"attention"_s);
        QCOMPARE(m_engine->row(2).value(u"state"_s).toString(), u"Needs attention: still running"_s);
    }

    void no_token_or_key_reaches_the_window()
    {
        openLoaded();
        for (int id = 1; id <= 4; ++id) {
            m_engine->select(id);
            const QString seen = window();
            QVERIFY(!seen.contains(LEAKED));
            QVERIFY(!seen.contains(HOOKKEY));
        }
        // a name that is a known secret is shown; anything else is only "set"
        QCOMPARE(field(u"telegram"_s, 1, u"bot_token_secret"_s).value(u"savedName"_s).toString(), u"tg-mira"_s);
        const QVariantMap leaked = field(u"discord"_s, 4, u"bot_token_secret"_s);
        QVERIFY(leaked.value(u"saved"_s).toBool());
        QVERIFY(leaked.value(u"savedName"_s).toString().isEmpty());
        QCOMPARE(field(u"discord"_s, 4, u"guild_id"_s).value(u"value"_s).toString(), u"4411"_s);
        QVERIFY(field(u"webhook"_s, 3, u"url"_s).value(u"saved"_s).toBool());
    }

    void a_new_token_is_saved_as_a_secret_and_only_its_name_is_stored()
    {
        openLoaded();
        g_log.clear();
        const QtMessageHandler before = qInstallMessageHandler(capture);
        const bool ok = run([&] { m_engine->add(u"pip"_s, u"telegram"_s, {}, {{u"bot_token_secret"_s, TOKEN}}); });
        qInstallMessageHandler(before);
        QVERIFY(ok);
        const QString name = stored(u"pip"_s, u"telegram"_s).value(u"config"_s).toObject()
                                 .value(u"bot_token_secret"_s).toString();
        QVERIFY(name == u"channel-telegram-pip-bot-token"_s);
        bool saved = false;
        for (const QJsonValue &v : get("/__fake/secrets"))
            if (v.toObject().value(u"name"_s) == name)
                saved = v.toObject().value(u"value"_s).toString() == TOKEN
                        && v.toObject().value(u"agents"_s).toArray().isEmpty(); // a grant could be read back
        QVERIFY(saved);
        QVERIFY(!window().contains(TOKEN));
        QVERIFY(!g_log.join(u'\n').contains(TOKEN));
        QCOMPARE(m_engine->current().value(u"agentName"_s).toString(), u"pip"_s);
    }

    void a_taken_secret_name_is_never_overwritten()
    {
        openLoaded();
        QVERIFY(run([&] { m_engine->add(u"pip"_s, u"telegram"_s, {}, {{u"bot_token_secret"_s, TOKEN}}); }));
        QVERIFY(run([&] { m_engine->add(u"pip"_s, u"telegram"_s, {}, {{u"bot_token_secret"_s, TOKEN + u"2"_s}}); }));
        QCOMPARE(stored(u"pip"_s, u"telegram"_s).value(u"config"_s).toObject().value(u"bot_token_secret"_s).toString(),
                 u"channel-telegram-pip-bot-token-2"_s);
    }

    void nothing_is_sent_without_what_the_kind_asks_for()
    {
        openLoaded();
        m_engine->add({}, u"telegram"_s, {}, {{u"bot_token_secret"_s, TOKEN}});
        QVERIFY(!m_engine->actionError().isEmpty());
        m_engine->clearMessages();
        m_engine->add(u"pip"_s, u"telegram"_s, {}, {});
        QVERIFY(!m_engine->actionError().isEmpty());
        m_engine->clearMessages();
        m_engine->add(u"pip"_s, u"email"_s,
                      {{u"smtp_host"_s, u"a"_s}, {u"imap_host"_s, u"b"_s}, {u"smtp_port"_s, u"port"_s},
                       {u"email_secret"_s, u"mail-mira"_s}}, {});
        QVERIFY(!m_engine->actionError().isEmpty());
        QCOMPARE(changes(), QStringList());
    }

    void a_change_keeps_what_was_not_touched_and_stays_off()
    {
        openLoaded();
        QVERIFY(run([&] { m_engine->save(2, {{u"smtp_host"_s, u"mail.example.com"_s}, {u"smtp_port"_s, u"465"_s},
                                              {u"imap_host"_s, u"imap.example.com"_s}}, {}); }));
        const QJsonObject row = stored(u"mira"_s, u"email"_s);
        const QJsonObject config = row.value(u"config"_s).toObject();
        QCOMPARE(config.value(u"smtp_host"_s).toString(), u"mail.example.com"_s);
        QCOMPARE(config.value(u"smtp_port"_s), QJsonValue(465));
        QCOMPARE(config.value(u"email_secret"_s).toString(), u"mail-mira"_s);
        QCOMPARE(row.value(u"enabled"_s), QJsonValue(false));
        QCOMPARE(m_engine->selected(), row.value(u"id"_s).toInt());
        // a hidden address left blank is kept
        QVERIFY(run([&] { m_engine->save(3, {{u"url"_s, QString()}}, {}); }));
        QVERIFY(stored(u"scout"_s, u"webhook"_s).value(u"config"_s).toObject().value(u"url"_s).toString().contains(HOOKKEY));
    }

    void a_member_changes_a_plain_field_and_the_saved_secret_stays()
    {
        openLoaded({{u"member"_s, true}});
        QVERIFY(run([&] { m_engine->save(2, {{u"smtp_host"_s, u"mail.example.com"_s}, {u"smtp_port"_s, u"587"_s},
                                              {u"imap_host"_s, u"imap.example.com"_s}}, {}); }));
        const QJsonObject config = stored(u"mira"_s, u"email"_s).value(u"config"_s).toObject();
        QCOMPARE(config.value(u"smtp_host"_s).toString(), u"mail.example.com"_s);
        QCOMPARE(config.value(u"email_secret"_s).toString(), u"mail-mira"_s);
    }

    void a_value_under_a_key_the_kind_does_not_list_is_never_shown()
    {
        openLoaded({{u"channels"_s, QJsonArray{QJsonObject{
            {u"id"_s, 9}, {u"agent_name"_s, u"mira"_s}, {u"type"_s, u"telegram"_s}, {u"enabled"_s, true},
            {u"config"_s, QJsonObject{{u"bot_token"_s, TOKEN}}}}}}});
        m_engine->select(9);
        QCOMPARE(m_engine->current().value(u"fields"_s).toList().size(), 1);
        QVERIFY(!window().contains(TOKEN));
    }

    void the_switch_sets_a_state_and_remove_takes_that_one()
    {
        openLoaded();
        QVERIFY(run([&] { m_engine->setEnabled(1, false); }));
        QCOMPARE(stored(u"mira"_s, u"telegram"_s).value(u"enabled"_s), QJsonValue(false));
        QVERIFY(run([&] { m_engine->remove(3); }));
        QVERIFY(stored(u"scout"_s, u"webhook"_s).isEmpty());
        QCOMPARE(changes(), (QStringList{u"POST /api/channels/1/toggle"_s, u"DELETE /api/channels/scout/webhook"_s}));
    }

    void a_member_sees_their_own_and_cannot_save_a_token()
    {
        openLoaded({{u"member"_s, true}});
        QCOMPARE(m_engine->groups().size(), 1);
        QVERIFY(!m_engine->canSaveTokens());
        QVERIFY(!run([&] { m_engine->add(u"scout"_s, u"web-chat"_s, {}, {}); }));
        QVERIFY(stored(u"scout"_s, u"web-chat"_s).isEmpty());
        QVERIFY(!m_engine->actionError().isEmpty());
        QVERIFY(!run([&] { m_engine->add(u"mira"_s, u"discord"_s, {}, {{u"bot_token_secret"_s, TOKEN}}); }));
        QVERIFY(stored(u"mira"_s, u"discord"_s).isEmpty());
        // nor as a "name": it cannot be checked, so it could be the token itself
        m_engine->clearMessages();
        m_engine->add(u"mira"_s, u"discord"_s, {{u"bot_token_secret"_s, TOKEN}}, {});
        QVERIFY(!m_engine->actionError().isEmpty());
        QVERIFY(stored(u"mira"_s, u"discord"_s).isEmpty());
        QVERIFY(!window().contains(TOKEN));
    }

    void a_refused_channel_takes_its_new_secret_back()
    {
        openLoaded({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/channels"_s}, {u"method"_s, u"POST"_s},
                                            {u"status"_s, 400}, {u"times"_s, 1},
                                            {u"message"_s, u"SERVER-WORDS"_s}}}});
        QVERIFY(!run([&] { m_engine->add(u"pip"_s, u"telegram"_s, {}, {{u"bot_token_secret"_s, TOKEN}}); }));
        QVERIFY(waitFor([&] { return get("/__fake/secrets").size() == 2; }));
        QVERIFY(!window().contains(u"SERVER-WORDS"_s));
        QVERIFY(!window().contains(TOKEN));
    }

    void a_failed_read_keeps_the_last_list_and_hides_the_servers_words()
    {
        openLoaded();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/channels"_s}, {u"status"_s, 500},
                                                {u"times"_s, 99}, {u"message"_s, u"SERVER-WORDS"_s}}}});
        m_engine->refresh();
        QVERIFY(waitFor([this] { return !m_engine->errorText().isEmpty(); }));
        QCOMPARE(m_engine->count(), 4);
        QVERIFY(!window().contains(u"SERVER-WORDS"_s));
    }
};

QTEST_MAIN(TstChannelsEngine)
#include "tst_channels_engine.moc"

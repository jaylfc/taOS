// SPDX-License-Identifier: AGPL-3.0-or-later
// The Providers engine against the fake controller: what it says about each
// provider, and what each change does and does not send. No check here prints a
// key: keys are compared by their SHA-256, in QVERIFY.
#include <QCryptographicHash>

#include "apphost.h"
#include "providersengine.h"

using namespace Qt::StringLiterals;
using Taos::Apps::ProvidersEngine;

namespace {
const QString KEY = u"sk-test-NOT-A-KEY-engine-4471"_s;
QString sha(const QString &s)
{
    return QString::fromLatin1(QCryptographicHash::hash(s.toUtf8(), QCryptographicHash::Sha256).toHex());
}
} // namespace

class TstProvidersEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    std::unique_ptr<AppHost> m_host;
    std::unique_ptr<ProvidersEngine> m_engine;

    void open(const QJsonObject &config = {})
    {
        m_engine.reset();
        m_host.reset();
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"seed"_s, u"design"_s}, {u"member"_s, false}, {u"fail"_s, QJsonValue()},
                        {u"delay_ms"_s, 0}, {u"echo_secret"_s, QJsonValue()}, {u"models_source"_s, QJsonValue()}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = std::make_unique<AppHost>(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.providers"_s);
        QVERIFY(m_host->waitSignedIn());
        m_engine = std::make_unique<ProvidersEngine>();
        m_engine->setSession(&m_host->session());
        m_engine->setRunning(true);
    }
    void openLoaded(const QJsonObject &config = {})
    {
        open(config);
        QVERIFY(waitFor([this] { return m_engine->loaded() && !m_engine->loading(); }));
    }
    QJsonObject stats() { return QJsonDocument::fromJson(m_fake->get("/__fake/stats")).object(); }
    QStringList secrets() { return stats().value(u"secrets"_s).toObject().keys(); }
    QString secretSha(const QString &n) { return stats().value(u"secrets"_s).toObject().value(n).toString(); }
    QJsonObject serverRow(const QString &name)
    {
        for (const QJsonValue &v : stats().value(u"providers"_s).toArray())
            if (v.toObject().value(u"name"_s).toString() == name)
                return v.toObject();
        return {};
    }
    QStringList calls()
    {
        QStringList out;
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/calls")).array())
            out << v.toString();
        return out;
    }
    QStringList changes()
    {
        QStringList out = calls();
        out.removeIf([](const QString &c) { return c.startsWith(u"GET "_s); });
        return out;
    }
    /// Run one change and wait for its end; false when it did not succeed.
    bool run(const std::function<void()> &change)
    {
        QSignalSpy spy(m_engine.get(), &ProvidersEngine::done);
        change();
        if (!waitFor([&] { return !spy.isEmpty(); }, 15000))
            return false;
        const bool ok = spy.first().at(1).toBool();
        waitFor([this] { return !m_engine->loading(); });
        return ok;
    }
    static QVariantMap newOne(const QString &name = u"Kilo"_s, const QString &type = u"kilocode"_s,
                              const QString &url = u"https://api.kilo.ai/api/gateway"_s)
    {
        return {{u"name"_s, name}, {u"type"_s, type}, {u"url"_s, url}};
    }
    static QString fieldsText(const QVariantMap &m)
    {
        return QString::fromUtf8(QJsonDocument::fromVariant(m).toJson(QJsonDocument::Compact));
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

    void the_list_is_grouped_and_worded()
    {
        openLoaded();
        const QVariantList groups = m_engine->groups();
        QCOMPARE(groups.size(), 3);
        QCOMPARE(groups.at(0).toMap().value(u"title"_s).toString(), u"Online services"_s);
        QCOMPARE(groups.at(1).toMap().value(u"title"_s).toString(), u"On the controller"_s);
        QCOMPARE(groups.at(2).toMap().value(u"title"_s).toString(), u"On other machines"_s);
        QCOMPARE(m_engine->row(u"OpenRouter"_s).value(u"state"_s).toString(), u"ok"_s);
        QCOMPARE(m_engine->row(u"OpenRouter"_s).value(u"words"_s).toString(), u"312 models"_s);
        QCOMPARE(m_engine->row(u"Nous Portal"_s).value(u"state"_s).toString(), u"bad"_s);
        QCOMPARE(m_engine->row(u"Nous Portal"_s).value(u"words"_s).toString(), u"Not answering"_s);
        QCOMPARE(m_engine->row(u"OpenAI"_s).value(u"state"_s).toString(), u"off"_s);
        QCOMPARE(m_engine->row(u"OpenAI"_s).value(u"words"_s).toString(), u"Switched off"_s);
        const QVariantMap worker = m_engine->row(u"studio/llama-cpp"_s);
        QCOMPARE(worker.value(u"title"_s).toString(), u"Studio PC"_s);
        QCOMPARE(worker.value(u"words"_s).toString(), u"llama.cpp, 2 models"_s);
        QCOMPARE(m_engine->row(u"OpenRouter"_s).value(u"address"_s).toString(), u"openrouter.ai/api/v1"_s);
        QVERIFY(m_engine->row(u"OpenRouter"_s).value(u"statusLine"_s).toString().startsWith(u"Answered in 0.2 s"_s));
        m_engine->setQuery(u"deep"_s);
        QCOMPARE(m_engine->groups().size(), 1);
    }

    void no_key_is_only_said_when_there_is_none()
    {
        openLoaded();
        QCOMPARE(m_engine->row(u"OpenRouter"_s).value(u"keyState"_s).toString(), u"stored"_s);
        QCOMPARE(m_engine->row(u"OpenAI"_s).value(u"keyState"_s).toString(), u"inline"_s);
        QCOMPARE(m_engine->row(u"OpenAI"_s).value(u"keyWords"_s).toString(), u"Key saved in the settings file"_s);
        QCOMPARE(m_engine->row(u"Ollama"_s).value(u"keyState"_s).toString(), u"none"_s);
        QCOMPARE(m_engine->row(u"Ollama"_s).value(u"keyWords"_s).toString(), u"Not required"_s);
    }

    void used_by_names_the_agents()
    {
        openLoaded();
        QVERIFY(waitFor([this] { return m_engine->row(u"OpenRouter"_s).value(u"usedByKnown"_s).toBool(); }));
        QCOMPARE(m_engine->row(u"OpenRouter"_s).value(u"usedBy"_s).toString(), u"Mira, Pip and 1 more"_s);
        QCOMPARE(m_engine->row(u"Ollama"_s).value(u"usedBy"_s).toString(), u"Scout"_s);
        QCOMPARE(m_engine->row(u"Nous Portal"_s).value(u"usedBy"_s).toString(), u"No agent"_s);
    }

    void unreadable_agents_is_not_no_agent()
    {
        openLoaded({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/agents"_s}, {u"status"_s, 500}, {u"times"_s, 99}}}});
        QVERIFY(waitFor([this] {
            return m_engine->row(u"Nous Portal"_s).value(u"usedBy"_s).toString() == u"Could not read the agents"_s;
        }));
        QVERIFY(!m_engine->row(u"Nous Portal"_s).value(u"usedByKnown"_s).toBool());
    }

    void a_slow_list_stays_on_the_screen()
    {
        openLoaded();
        m_fake->config({{u"delay_ms"_s, 800}, {u"delay_path"_s, u"/api/providers"_s}});
        m_engine->refresh();
        QVERIFY(m_engine->loading());
        QVERIFY(m_engine->loaded());
        QCOMPARE(m_engine->count(), 6);
        m_engine->refresh(); // asked again while one is out: no second request now
        QVERIFY(waitFor([this] { return !m_engine->loading(); }));
    }

    void failed_key_save_adds_nothing()
    {
        openLoaded({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/secrets"_s}, {u"status"_s, 500}, {u"times"_s, 9}}}});
        QVERIFY(!run([this] { m_engine->add(newOne(), KEY); }));
        QCOMPARE(m_engine->actionError(), u"The key could not be saved. Nothing was added."_s);
        QVERIFY(serverRow(u"Kilo"_s).isEmpty());
        QVERIFY(!calls().contains(u"POST /api/providers"_s));
    }

    void failed_add_removes_the_new_key()
    {
        openLoaded({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/providers"_s}, {u"method"_s, u"POST"_s},
                                              {u"status"_s, 400}}}});
        const QStringList before = secrets();
        QVERIFY(!run([this] { m_engine->add(newOne(), KEY); }));
        QCOMPARE(secrets(), before);
        QVERIFY(calls().contains(u"DELETE /api/secrets/provider-Kilo-key"_s));
        QVERIFY(m_engine->actionError().contains(u"Nothing was added"_s));
    }

    void an_add_that_happened_but_answered_badly_keeps_the_key()
    {
        openLoaded({{u"add_then_fail"_s, 500}});
        QVERIFY(run([this] { m_engine->add(newOne(), KEY); }));
        QCOMPARE(serverRow(u"Kilo"_s).value(u"api_key_secret"_s).toString(), u"provider-Kilo-key"_s);
        QVERIFY(secretSha(u"provider-Kilo-key"_s) == sha(KEY));
    }

    void a_pasted_key_is_trimmed_and_a_taken_secret_name_is_not_written_over()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->remove(u"DeepSeek"_s, false); }));
        const QString kept = secretSha(u"provider-DeepSeek-key"_s);
        QVERIFY(run([this] {
            m_engine->add(newOne(u"DeepSeek"_s, u"deepseek"_s, u"https://api.deepseek.com"_s),
                          u"  "_s + KEY + u" \r\n"_s);
        }));
        QVERIFY(secretSha(u"provider-DeepSeek-key"_s) == kept);
        QVERIFY(secretSha(u"provider-DeepSeek-key-2"_s) == sha(KEY));
        QCOMPARE(serverRow(u"DeepSeek"_s).value(u"api_key_secret"_s).toString(), u"provider-DeepSeek-key-2"_s);
        QCOMPARE(m_engine->selected(), u"DeepSeek"_s);
    }

    void a_taken_name_is_said_before_anything_is_sent()
    {
        openLoaded();
        QVERIFY(!run([this] { m_engine->add(newOne(u"Ollama"_s), KEY); }));
        QCOMPARE(m_engine->actionError(), u"That name is taken. Choose another."_s);
        QVERIFY(changes().isEmpty());
    }

    void words_after_adding_say_nothing_about_the_key_unless_models_were_found()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->add(newOne(), KEY); }));
        QCOMPARE(m_engine->notice(), u"Added."_s);
        openLoaded({{u"models_source"_s, u"discovered"_s}});
        QVERIFY(run([this] { m_engine->add(newOne(), KEY); }));
        QCOMPARE(m_engine->notice(), u"Added. Models were found with it."_s);
    }

    void replacing_a_key_makes_the_controller_look_again()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->replaceKey(u"OpenRouter"_s, KEY + u"\n"_s); }));
        QVERIFY(secretSha(u"provider-OpenRouter-key"_s) == sha(KEY));
        QCOMPARE(changes(), (QStringList{u"PUT /api/secrets/provider-OpenRouter-key"_s,
                                         u"PATCH /api/providers/OpenRouter"_s}));
        QCOMPARE(calls().last(), u"GET /api/providers"_s);
    }

    void a_key_in_the_settings_file_is_replaced_by_a_stored_one()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->replaceKey(u"OpenAI"_s, KEY); }));
        QCOMPARE(serverRow(u"OpenAI"_s).value(u"api_key_secret"_s).toString(), u"provider-OpenAI-key"_s);
        QCOMPARE(m_engine->row(u"OpenAI"_s).value(u"keyState"_s).toString(), u"stored"_s);
    }

    void a_new_key_that_could_not_be_used_is_removed_again()
    {
        openLoaded({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/providers/OpenAI"_s}, {u"method"_s, u"PATCH"_s},
                                              {u"status"_s, 400}}}});
        const QStringList before = secrets();
        QVERIFY(!run([this] { m_engine->replaceKey(u"OpenAI"_s, KEY); }));
        QCOMPARE(secrets(), before);
    }

    void a_write_once_key_is_said_as_such()
    {
        openLoaded({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/secrets"_s}, {u"status"_s, 409}, {u"times"_s, 9}}}});
        QVERIFY(!run([this] { m_engine->replaceKey(u"OpenRouter"_s, KEY); }));
        QCOMPARE(m_engine->actionError(), u"This saved key cannot be changed."_s);
    }

    void changes_patch_and_never_delete()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->setEnabled(u"OpenRouter"_s, false); }));
        QVERIFY(run([this] { m_engine->setUrl(u"Ollama"_s, u"http://localhost:11500"_s); }));
        QVERIFY(run([this] { m_engine->setKeepAlive(u"Ollama"_s, 30); }));
        QVERIFY(run([this] { m_engine->setAutoManage(u"Ollama"_s, true); }));
        QVERIFY(run([this] { m_engine->start(u"Ollama"_s); }));
        QVERIFY(run([this] { m_engine->stop(u"Ollama"_s); }));
        for (const QString &c : changes())
            QVERIFY2(c.startsWith(u"PATCH "_s) || c.startsWith(u"POST "_s), qPrintable(c));
        QCOMPARE(serverRow(u"OpenRouter"_s).value(u"enabled"_s).toBool(true), false);
        QCOMPARE(serverRow(u"Ollama"_s).value(u"url"_s).toString(), u"http://localhost:11500"_s);
        QCOMPARE(serverRow(u"Ollama"_s).value(u"keep_alive_minutes"_s).toInt(), 30);
    }

    void removing_keeps_the_key_unless_asked()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->remove(u"DeepSeek"_s, false); }));
        QVERIFY(secrets().contains(u"provider-DeepSeek-key"_s));
        QVERIFY(run([this] { m_engine->remove(u"OpenRouter"_s, true); }));
        QVERIFY(!secrets().contains(u"provider-OpenRouter-key"_s));
        QVERIFY(serverRow(u"OpenRouter"_s).isEmpty());
    }

    void shared_key_is_never_deleted()
    {
        openLoaded();
        QVERIFY(run([this] { m_engine->replaceKey(u"DeepSeek"_s, KEY); }));
        // a second provider on the same secret, added behind the app's back after its list was read
        QJsonArray rows = stats().value(u"providers"_s).toArray();
        rows.append(QJsonObject{{u"name"_s, u"Twin"_s}, {u"type"_s, u"deepseek"_s}, {u"url"_s, u"http://twin"_s},
                                {u"api_key_secret"_s, u"provider-DeepSeek-key"_s}});
        m_fake->config({{u"providers"_s, rows}});
        QVERIFY(run([this] { m_engine->remove(u"DeepSeek"_s, true); }));
        QVERIFY(secrets().contains(u"provider-DeepSeek-key"_s));
        QVERIFY(m_engine->notice().contains(u"Another provider uses the key"_s));
    }

    void member_sees_no_changes()
    {
        openLoaded({{u"member"_s, true}});
        QVERIFY(!m_engine->admin());
        QCOMPARE(m_engine->count(), 6);
        QVERIFY(m_engine->errorText().isEmpty());
        for (const QString &n : {u"OpenRouter"_s, u"OpenAI"_s, u"Ollama"_s})
            QVERIFY(!m_engine->row(n).value(u"editable"_s).toBool());
        // the controller sends a member no inline key, so the app cannot say there is none
        QCOMPARE(m_engine->row(u"OpenAI"_s).value(u"keyWords"_s).toString(), u"Only an administrator can see this"_s);
        m_engine->add(newOne(), KEY);
        m_engine->remove(u"Ollama"_s, true);
        m_engine->setEnabled(u"Ollama"_s, false);
        m_engine->replaceKey(u"OpenRouter"_s, KEY);
        QTest::qWait(300);
        QVERIFY(changes().isEmpty());
    }

    void worker_providers_are_read_only()
    {
        openLoaded();
        const QVariantMap w = m_engine->row(u"studio/llama-cpp"_s);
        QVERIFY(!w.value(u"editable"_s).toBool());
        QVERIFY(!w.value(u"managed"_s).toBool());
        QCOMPARE(w.value(u"machine"_s).toString(), u"Studio PC"_s);
        m_engine->setEnabled(u"studio/llama-cpp"_s, false);
        m_engine->remove(u"studio/llama-cpp"_s, false);
        m_engine->start(u"studio/llama-cpp"_s);
        QTest::qWait(300);
        QVERIFY(changes().isEmpty());
        QVERIFY(m_engine->row(u"Ollama"_s).value(u"managed"_s).toBool());
        QVERIFY(!m_engine->row(u"OpenRouter"_s).value(u"managed"_s).toBool());
    }

    void no_key_in_anything_the_engine_says()
    {
        openLoaded({{u"echo_secret"_s, u"raw_text"_s}});
        QVERIFY(!run([this] { m_engine->add(newOne(), KEY); }));
        QString said = m_engine->actionError() + m_engine->notice() + m_engine->errorText();
        for (const QVariant &g : m_engine->groups())
            said += fieldsText(g.toMap());
        said += fieldsText(m_engine->current());
        QVERIFY(!said.contains(KEY));
    }
};

QTEST_MAIN(TstProvidersEngine)
#include "tst_providers_engine.moc"

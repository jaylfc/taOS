// SPDX-License-Identifier: AGPL-3.0-or-later
// Live query tests for the Store: an event from /api/os/events updates the
// open Store window without reopening it.
#include <QSignalSpy>
#include <QtTest>

#include "tst_apps_logic.h"  // provides FakeHost, waitFor, control, etc.

using namespace Qt::StringLiterals;

class TstStoreLive : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void initTestCase()
    {
        // Ensure the fake store controller is running
        QVERIFY2(fake_ok(), "python3 fake store controller did not start");
    }
    void init()
    {
        fake.reset();
        fake.config({{u"store"_s, u"seed"_s}});
    }

    // ---- store.apps.changed -------------------------------------------------
    void store_apps_changed_updates_the_open_store_window()
    {
        // Start the Store engine with the fake controller
        start(false, 0);
        loaded();

        const int before = m_e->installedRows().size();

        // another device (the CLI) installs an app
        m_fake->post("/__fake/store", {{u"store"_s, u"seed"_s}, {u"admin"_s, true},
            {u"outcome"_s, QJsonObject{{u"gitea"_s, QJsonObject{{u"status"_s, 200}, {u"body"_s, QJsonObject{{u"ok"_s, true}}}}}}}});
        control({{u"events"_s, QJsonObject{{u"kind"_s, u"store.apps.changed"_s}}}});

        QVERIFY(waitFor([&] {
            return m_e->installedRows().size() > before;
        }, 15000));

        // the new app appears exactly once
        int count = 0;
        for (const QVariant &v : m_e->installedRows())
            if (v.toMap().value(u"id"_s).toString() == u"gitea"_s)
                ++count;
        QCOMPARE(count, 1);
    }

    void store_update_available_shows_in_open_store()
    {
        start(false, 0);
        loaded();

        // Simulate an update becoming available
        m_fake->post("/__fake/store", {{u"store"_s, u"seed"_s}, {u"admin"_s, true},
            {u"outcome"_s, QJsonObject{{u"n8n"_s, QJsonObject{{u"status"_s, 200}, {u"body"_s, QJsonObject{{u"ok"_s, true}}}}}}}});
        control({{u"events"_s, QJsonObject{{u"kind"_s, u"store.apps.changed"_s}}}});

        QVERIFY(waitFor([&] {
            return m_e->app(u"n8n"_s).value(u"updateAvailable"_s).toBool();
        }, 15000));
    }

    // ---- stream drop and return catches up ---------------------------------
    void store_stream_drops_and_returns_catches_up()
    {
        start(false, 0);
        loaded();

        // Simulate stream dropping
        fake.config({{u"drop_sse"_s, true}});
        // Event sent while stream is down
        m_fake->post("/__fake/store", {{u"store"_s, u"seed"_s}, {u"admin"_s, true},
            {u"outcome"_s, QJsonObject{{u"searxng"_s, QJsonObject{{u"status"_s, 200}, {u"body"_s, QJsonObject{{u"ok"_s, true}}}}}}}});
        control({{u"events"_s, QJsonObject{{u"kind"_s, u"store.apps.changed"_s}}}});

        // Stream comes back
        fake.config({{u"drop_sse"_s, false}});
        control({{u"events"_s, QJsonObject{{u"kind"_s, u"store.apps.changed"_s}}}});

        QVERIFY(waitFor([&] {
            return m_e->installedRows().size() > 0;
        }, 15000));
    }

private:
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    StoreEngine *m_e = nullptr;
    Testing::FakeController fake;  // the testing fake controller

    void start(bool admin = false, int catalogFail = 0)
    {
        delete m_e;
        m_e = nullptr;
        delete m_host;
        m_host = nullptr;
        QString data = QDir::tempPath() + u'/' + QString::number(QRandomGenerator::global()->generate());
        QDir().mkpath(data);
        m_fake->config({{u"store"_s, u"seed"_s}, {u"admin"_s, admin}, {u"outcome"_s, QJsonObject()}, {u"catalog_fail"_s, catalogFail}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.store"_s);
        QVERIFY(m_host->waitSignedIn());
        m_e = new StoreEngine;
        m_e->setWebappOptions(TaosWebapp::Options::fromEnvironment());
        m_e->setThemePaths({});
        m_e->setBuiltinWebapps(QJsonArray());
        m_e->setSession(&m_host->session());
        m_e->setRunning(true);
    }

    void loaded() { QVERIFY(waitFor([this] { return m_e->loaded() && m_e->profileId() == u"cpu-only"_s && !m_e->app(u"qwen3-8b"_s).value(u"fit"_s).toString().isEmpty(); })); }
};

QTEST_MAIN(TstStoreLive)
#include "moc_tst_store_live.cpp"

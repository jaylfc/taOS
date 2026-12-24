// SPDX-License-Identifier: AGPL-3.0-or-later
// The Cluster devices engine against the fake controller: last-seen words,
// the web's labels, the controller's list and rights, a save that waits for
// the answer, a failure that puts the switch back, and a late answer that
// belongs to a device which is no longer open.
#include "apphost.h"
#include "clusterdevices.h"

#include <QDateTime>
#include <QElapsedTimer>
#include <QJsonDocument>
#include <QTimeZone>

using namespace Qt::StringLiterals;
using namespace Taos::Apps;

class TstClusterLogic : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    ClusterDevices *m_dev = nullptr;

    void start(const QJsonObject &extra = {})
    {
        delete m_dev;
        m_dev = nullptr;
        QJsonObject cfg{{u"devices"_s, u"seed"_s}, {u"rights_missing"_s, false}, {u"list_fail"_s, 0},
                        {u"list_delay_ms"_s, 0}, {u"rights_delay_ms"_s, 0}, {u"save_delay_ms"_s, 0},
                        {u"save_fail"_s, QJsonObject()}};
        for (auto it = extra.constBegin(); it != extra.constEnd(); ++it)
            cfg.insert(it.key(), it.value());
        m_fake->config(cfg);
        if (!m_host) {
            m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
            QVERIFY(m_host->waitSignedIn());
        }
        m_dev = new ClusterDevices;
        m_dev->setSession(&m_host->session());
        m_dev->setRunning(true);
    }
    void loaded() { QVERIFY(waitFor([this] { return m_dev->loaded() && !m_dev->loading(); })); }
    bool rightIs(const QString &right, bool on) { return m_dev->rightOn(right) == on; }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_dev;
        delete m_host;
        delete m_fake;
    }
    void cleanup()
    {
        delete m_dev;
        m_dev = nullptr;
    }

    void seen_words_are_words()
    {
        const QDateTime now = QDateTime(QDate(2026, 6, 8), QTime(12, 0, 0), QTimeZone::UTC);
        const qint64 ms = now.toMSecsSinceEpoch();
        const double sec = ms / 1000.0;
        QCOMPARE(ClusterDevices::seenWordsAt(0, ms), u"never"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(-5, ms), u"never"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec + 30, ms), u"just now"_s); // a clock slightly ahead
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 30, ms), u"just now"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 60, ms), u"1 minute ago"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 180, ms), u"3 minutes ago"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 3600, ms), u"1 hour ago"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 5 * 3600, ms), u"5 hours ago"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 86400, ms), u"1 day ago"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 6 * 86400, ms), u"6 days ago"_s);
        QCOMPARE(ClusterDevices::seenWordsAt(sec - 7 * 86400, ms), u"1 Jun"_s);
    }

    void kind_words_name_the_platform()
    {
        QCOMPARE(ClusterDevices::kindWords(u"ios"_s), u"iPhone"_s);
        QCOMPARE(ClusterDevices::kindWords(u"android"_s), u"Android"_s);
        QCOMPARE(ClusterDevices::kindWords(u"watchos"_s), u"Watch"_s);
        QCOMPARE(ClusterDevices::kindWords(u"wearos"_s), u"Wear OS"_s);
        QCOMPARE(ClusterDevices::kindWords(u"embedded"_s), u"Board"_s);
        QCOMPARE(ClusterDevices::kindWords(u"fridge"_s), u"fridge"_s); // unknown, as the controller sent it
        QCOMPARE(ClusterDevices::kindWords({}), u"Unknown platform"_s);
    }

    void labels_and_hints_match_the_web()
    {
        QCOMPARE(ClusterDevices::rightLabel(u"agents:read"_s), u"See your agents"_s);
        QCOMPARE(ClusterDevices::rightLabel(u"decisions:answer"_s), u"Answer questions"_s);
        QCOMPARE(ClusterDevices::rightLabel(u"sessions:read"_s), u"See your coding sessions"_s);
        QCOMPARE(ClusterDevices::rightLabel(u"sessions:content"_s), u"Read what is written in your coding sessions"_s);
        QCOMPARE(ClusterDevices::rightHint(u"sessions:content"_s),
                 u"Shows what you and your agents wrote. That can include passwords."_s);
        QCOMPARE(ClusterDevices::rightLabel(u"sessions:steps"_s), u"See full commands and their output"_s);
        QCOMPARE(ClusterDevices::rightHint(u"sessions:steps"_s),
                 u"Shows full commands and what they printed. That often includes passwords and keys. Works only together with reading your coding sessions."_s);
        QCOMPARE(ClusterDevices::rightLabel(u"tasks:read"_s), u"See your tasks"_s);
        QCOMPARE(ClusterDevices::rightLabel(u"activity:read"_s), u"See which AI models your agents use"_s);
        QCOMPARE(ClusterDevices::rightHint(u"agents:read"_s), QString());
    }

    void an_unknown_right_has_no_label()
    {
        QCOMPARE(ClusterDevices::rightLabel(u"secrets:all"_s), QString());
        QCOMPARE(ClusterDevices::rightHint(u"secrets:all"_s), QString());
    }

    void the_list_names_kind_and_keeps_the_controllers_order()
    {
        start();
        loaded();
        QCOMPARE(m_dev->count(), 4);
        QStringList ids, kinds, seen;
        for (const QVariant &v : m_dev->devices()) {
            const QVariantMap d = v.toMap();
            ids << d.value(u"id"_s).toString();
            kinds << d.value(u"kind"_s).toString();
            seen << m_dev->seenWords(d.value(u"lastSeen"_s).toDouble(), QDateTime::currentMSecsSinceEpoch());
        }
        QCOMPARE(ids, (QStringList{u"phone-1"_s, u"watch-1"_s, u"board-1"_s, u"pixel-1"_s}));
        QCOMPARE(kinds, (QStringList{u"iPhone"_s, u"Watch"_s, u"Board"_s, u"Android"_s}));
        QCOMPARE(m_dev->device(u"phone-1"_s).value(u"name"_s).toString(), u"Jay's iPhone"_s);
        QCOMPARE(m_dev->device(u"board-1"_s).value(u"name"_s).toString(), u"board-1"_s); // no display name: the id
        QCOMPARE(seen.at(0), u"2 minutes ago"_s);
        QCOMPARE(seen.at(1), u"2 hours ago"_s);
        QCOMPARE(seen.at(2), u"3 days ago"_s);
        QCOMPARE(seen.at(3), u"never"_s);
        QVERIFY(m_dev->device(u"pixel-1"_s).value(u"blocked"_s).toBool());
        QStringList groupTitles;
        for (const QVariant &v : m_dev->groups())
            groupTitles << v.toMap().value(u"title"_s).toString();
        QCOMPARE(groupTitles, (QStringList{u"iPhone"_s, u"Android"_s, u"Watch"_s, u"Board"_s}));
    }

    void rights_follow_the_controllers_list_and_hide_an_unlabelled_one()
    {
        start();
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s; }));
        QStringList rights;
        for (const QVariant &v : m_dev->rights())
            rights << v.toMap().value(u"right"_s).toString();
        QCOMPARE(rights, (QStringList{u"agents:read"_s, u"decisions:answer"_s, u"sessions:read"_s, u"sessions:content"_s,
                                      u"sessions:steps"_s, u"tasks:read"_s, u"activity:read"_s}));
        QVERIFY(!rights.contains(u"secrets:all"_s));
        QVERIFY(m_dev->rightOn(u"agents:read"_s));
        QVERIFY(!m_dev->rightOn(u"sessions:content"_s));
        QCOMPARE(m_dev->rights().at(3).toMap().value(u"hint"_s).toString(),
                 ClusterDevices::rightHint(u"sessions:content"_s));

        m_dev->select(u"watch-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s && m_dev->rights().size() == 6; }));
        QStringList watch;
        for (const QVariant &v : m_dev->rights())
            watch << v.toMap().value(u"right"_s).toString();
        QVERIFY(!watch.contains(u"activity:read"_s)); // the controller did not list it
        QVERIFY(m_dev->rightOn(u"sessions:content"_s));
    }

    void a_save_stays_busy_until_the_answer_and_shows_that_answer()
    {
        start({{u"save_delay_ms"_s, 400}});
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s; }));
        QVERIFY(m_dev->rightOn(u"sessions:read"_s) == false);
        m_dev->setRight(u"sessions:read"_s, true);
        QVERIFY(m_dev->busy());
        QCOMPARE(m_dev->busyRight(), u"sessions:read"_s);
        QVERIFY(!m_dev->rightOn(u"sessions:read"_s)); // still the previous answer while it is saving
        m_dev->setRight(u"tasks:read"_s, false);      // ignored while one save is in flight
        QVERIFY(waitFor([this] { return !m_dev->busy(); }));
        QVERIFY(m_dev->rightOn(u"sessions:read"_s));
        QCOMPARE(m_fake->calls().size(), 1);
        const QJsonObject body = m_fake->calls().first().toObject().value(u"body"_s).toObject();
        QCOMPARE(body.value(u"right"_s).toString(), u"sessions:read"_s);
        QCOMPARE(body.value(u"enabled"_s).toBool(), true);
        QCOMPARE(body.keys(), (QStringList{u"enabled"_s, u"right"_s}));
    }

    void a_failed_save_keeps_the_previous_answer_and_says_why()
    {
        start({{u"save_fail"_s, QJsonObject{{u"status"_s, 500}, {u"body"_s, QJsonObject{{u"error"_s, u"disk full"_s}}}}}});
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s; }));
        m_dev->setRight(u"agents:read"_s, false);
        QVERIFY(waitFor([this] { return !m_dev->busy(); }));
        QVERIFY(m_dev->rightOn(u"agents:read"_s)); // unchanged
        QVERIFY2(m_dev->rightsError().contains(u"disk full"_s), qPrintable(m_dev->rightsError()));
        QCOMPARE(m_dev->rightsState(), u"ready"_s);
    }

    void a_late_answer_for_another_device_is_dropped()
    {
        start({{u"save_delay_ms"_s, 500}});
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s; }));
        m_dev->setRight(u"agents:read"_s, false);
        QVERIFY(m_dev->busy());
        m_dev->select(u"watch-1"_s);
        QVERIFY(waitFor([this] { return m_dev->selectedId() == u"watch-1"_s && m_dev->rightsState() == u"ready"_s; }));
        QVERIFY(m_dev->rightOn(u"agents:read"_s));
        QVERIFY(waitFor([this] { return m_fake->calls().size() == 1; }));
        QTest::qWait(200); // the phone's answer has had time to arrive
        QCOMPARE(m_dev->selectedId(), u"watch-1"_s);
        QVERIFY(m_dev->rightOn(u"agents:read"_s)); // the watch was not rewritten with the phone's answer
        QVERIFY(!m_dev->busy());
    }

    void an_old_controller_has_no_rights_route()
    {
        start({{u"rights_missing"_s, true}});
        loaded();
        QCOMPARE(m_dev->count(), 4); // the device list itself is there
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"old"_s; }));
        QVERIFY(m_dev->rights().isEmpty());
        QVERIFY2(m_dev->rightsError().contains(u"does not offer"_s) || m_dev->rightsError().contains(u"too old"_s)
                     || m_dev->rightsError().contains(u"cannot"_s),
                 qPrintable(m_dev->rightsError()));
    }

    void a_blocked_device_cannot_change_rights()
    {
        start();
        loaded();
        m_dev->select(u"pixel-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"unavailable"_s; }));
        QVERIFY(m_dev->rights().isEmpty());
        QVERIFY2(m_dev->rightsError().contains(u"blocked"_s), qPrintable(m_dev->rightsError()));
        QCOMPARE(m_dev->selectedId(), u"pixel-1"_s); // it is still in the list
    }

    void the_controller_being_away_keeps_the_last_list()
    {
        start();
        loaded();
        QCOMPARE(m_dev->count(), 4);
        const QString url = m_host->session().client()->baseUrl();
        QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        m_dev->refresh();
        QVERIFY(waitFor([this] { return m_dev->errorKind() == u"network"_s; }));
        QCOMPARE(m_dev->count(), 4);
        QVERIFY(m_dev->loaded());
        QVERIFY2(m_dev->errorText().contains(u"reach"_s), qPrintable(m_dev->errorText()));
        QVERIFY(m_host->session().client()->setBaseUrl(url));
    }

    void a_first_load_with_the_controller_away_is_not_an_empty_list()
    {
        if (!m_host) {
            m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
            QVERIFY(m_host->waitSignedIn());
        }
        const QString url = m_host->session().client()->baseUrl();
        QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        m_dev = new ClusterDevices;
        m_dev->setSession(&m_host->session());
        m_dev->setRunning(true);
        QVERIFY(waitFor([this] { return !m_dev->loading() && m_dev->errorKind() == u"network"_s; }));
        QVERIFY(!m_dev->loaded());
        QCOMPARE(m_dev->count(), 0);
        QVERIFY(m_host->session().client()->setBaseUrl(url));
    }

    void an_empty_list_is_empty()
    {
        start({{u"devices"_s, u"empty"_s}});
        loaded();
        const QJsonObject stats = QJsonDocument::fromJson(m_fake->get("/__fake/cluster")).object();
        QVERIFY(stats.value(u"device_gets"_s).toInt() >= 1); // the empty page was the controller's answer
        QCOMPARE(m_dev->count(), 0);
        QCOMPARE(m_dev->errorKind(), QString());
        QVERIFY(m_dev->groups().isEmpty());
    }

    void refresh_when_the_window_becomes_active()
    {
        start();
        loaded();
        m_dev->setWindowActive(true);
        m_fake->config({{u"rename"_s, QJsonObject{{u"id"_s, u"phone-1"_s}, {u"display_name"_s, u"Pocket"_s}}}});
        m_dev->setWindowActive(false);
        QCOMPARE(m_dev->device(u"phone-1"_s).value(u"name"_s).toString(), u"Jay's iPhone"_s);
        m_dev->setWindowActive(true);
        QVERIFY(waitFor([this] { return m_dev->device(u"phone-1"_s).value(u"name"_s).toString() == u"Pocket"_s; }));
    }

    void refresh_after_a_save_picks_up_a_change_made_elsewhere()
    {
        start();
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s; }));
        m_fake->config({{u"rename"_s, QJsonObject{{u"id"_s, u"watch-1"_s}, {u"display_name"_s, u"Wrist"_s}}}});
        m_dev->setRight(u"tasks:read"_s, false); // the save completes and the list is read again
        QVERIFY(waitFor([this] { return m_dev->device(u"watch-1"_s).value(u"name"_s).toString() == u"Wrist"_s; }));
    }

    void a_device_that_disappears_is_dropped()
    {
        start();
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s; }));
        m_fake->config({{u"remove"_s, u"phone-1"_s}});
        m_dev->refresh();
        QVERIFY(waitFor([this] { return m_dev->selectedId().isEmpty(); }));
        QCOMPARE(m_dev->count(), 3);
    }

    void the_list_stays_loading_until_the_controller_answers()
    {
        start({{u"list_delay_ms"_s, 400}});
        QVERIFY(m_dev->loading());
        QVERIFY(!m_dev->loaded());
        loaded();
        QCOMPARE(m_dev->count(), 4);
    }

    void the_list_and_rights_clear_when_the_person_changes()
    {
        start();
        loaded();
        m_dev->select(u"phone-1"_s);
        QVERIFY(waitFor([this] { return m_dev->rightsState() == u"ready"_s && m_dev->count() == 4; }));
        m_fake->config({{u"list_delay_ms"_s, 400}});
        QMetaObject::invokeMethod(&m_host->session(), "userChanged");
        QCOMPARE(m_dev->count(), 0);
        QVERIFY(m_dev->rights().isEmpty());
        QCOMPARE(m_dev->selectedId(), QString());
        QCOMPARE(m_dev->rightsState(), QString());
        QVERIFY(!m_dev->busy());
        QVERIFY(waitFor([this] { return m_dev->count() == 4 && m_dev->loaded() && !m_dev->loading(); }));
        QCOMPARE(m_dev->selectedId(), QString());

        m_fake->config({{u"list_delay_ms"_s, 200}});
        QMetaObject::invokeMethod(&m_host->session(), "userChanged");
        QCOMPARE(m_dev->count(), 0);
        m_dev->setRunning(false);
        QElapsedTimer clock;
        clock.start();
        while (clock.elapsed() < 700 && m_dev->count() == 0)
            QTest::qWait(20);
        QCOMPARE(m_dev->count(), 0);
        QVERIFY(m_dev->rights().isEmpty());
    }

    void every_kind_has_its_own_colour_and_red_is_not_one()
    {
        QCOMPARE(ClusterDevices::kindHue(u"ios"_s), u"blue"_s);
        QCOMPARE(ClusterDevices::kindHue(u"android"_s), u"green"_s);
        QCOMPARE(ClusterDevices::kindHue(u"watchos"_s), u"orange"_s);
        QCOMPARE(ClusterDevices::kindHue(u"wearos"_s), u"purple"_s);
        QCOMPARE(ClusterDevices::kindHue(u"embedded"_s), u"teal"_s);
        QCOMPARE(ClusterDevices::kindHue(u"fridge"_s), u"grey"_s);
        QCOMPARE(ClusterDevices::kindHue(QString()), u"grey"_s);
        const QStringList hues{ClusterDevices::kindHue(u"ios"_s), ClusterDevices::kindHue(u"android"_s),
                               ClusterDevices::kindHue(u"watchos"_s), ClusterDevices::kindHue(u"wearos"_s),
                               ClusterDevices::kindHue(u"embedded"_s), ClusterDevices::kindHue(u"fridge"_s)};
        QVERIFY(!hues.contains(u"red"_s));
        start();
        loaded();
        QCOMPARE(m_dev->device(u"phone-1"_s).value(u"hue"_s).toString(), u"blue"_s);
        QCOMPARE(m_dev->device(u"pixel-1"_s).value(u"hue"_s).toString(), u"green"_s);
        QCOMPARE(m_dev->device(u"watch-1"_s).value(u"hue"_s).toString(), u"orange"_s);
        QCOMPARE(m_dev->device(u"board-1"_s).value(u"hue"_s).toString(), u"teal"_s);
    }
};

QTEST_MAIN(TstClusterLogic)
#include "tst_cluster_logic.moc"

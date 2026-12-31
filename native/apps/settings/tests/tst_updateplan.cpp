// SPDX-License-Identifier: AGPL-3.0-or-later
// "Update for all machines": the plan against a stand-in controller, and the card of Settings > Software update.
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>

#include <utility>

#include "apphost.h"
#include "rig.h"
#include "taosqt/qmlregister.h"
#include "updateplan.h"

using namespace Qt::StringLiterals;
using namespace TaosSettings;

namespace {
const QString kPlan = u"/api/updates/plan"_s;

QJsonObject target() { return {{"commit", "new1111111"}, {"branch", "main"}, {"date", "2026-12-30T12:00:00Z"}}; }

QJsonObject device(const QString &id, const QString &name, const QJsonObject &more = {})
{
    QJsonObject d{{"device", id}, {"name", name}, {"kind", id == u"c1" ? "controller" : "worker"},
                  {"running", "old1111111"}, {"running_date", "2026-12-28T12:00:00Z"}};
    for (auto it = more.begin(); it != more.end(); ++it)
        d.insert(it.key(), it.value());
    return d;
}
QJsonObject machine(const QString &id, const QString &name, const QString &state, const QString &reason = {},
                    const QJsonValue &wentBack = QJsonValue())
{
    return device(id, name, {{"state", state}, {"reason", reason}, {"went_back", wentBack}});
}
QJsonObject preview(const QJsonArray &devices, const QJsonArray &strangers = {})
{
    return {{"target", target()}, {"devices", devices}, {"not_paired", strangers}};
}
QJsonObject plan(const QString &status, const QJsonArray &devices, bool stopping = false)
{
    return {{"id", "p1"}, {"status", status}, {"reason", ""}, {"stopping", stopping}, {"target", target()},
            {"devices", devices}, {"not_paired", QJsonArray()}};
}
QJsonArray three()
{
    return {device(u"c1"_s, u"pi"_s, {{"needed", true}}), device(u"w1"_s, u"office"_s, {{"needed", QJsonValue()}}),
            device(u"w2"_s, u"studio"_s, {{"needed", false}})};
}
QString at(const QVariantList &rows, int i, const char *key) { return rows.value(i).toMap().value(QLatin1String(key)).toString(); }
} // namespace

class TstUpdatePlan : public QObject
{
    Q_OBJECT
    std::unique_ptr<FakeHost> m_fake;
    std::unique_ptr<Taos::Client> m_client;
    std::unique_ptr<UpdatePlan> m_plan;

    void server(const QJsonObject &o) { m_fake->config(o); }
    int looks() { return int(sent(u"GET"_s, kPlan).size()); }
    QJsonArray sent(const QString &method, const QString &path)
    {
        QJsonArray out;
        for (const QJsonValue &v : m_fake->calls())
            if (v["method"].toString() == method && v["path"].toString() == path)
                out << v["body"];
        return out;
    }
    bool open()
    {
        m_plan->setActive(true);
        return waitFor([&] { return m_plan->phase() == u"ready"; });
    }
    bool idle() { return waitFor([&] { return !m_plan->busy(); }); }

private Q_SLOTS:
    void initTestCase() { Taos::registerQmlTypes(); }
    void init()
    {
        QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom));
        m_fake = std::make_unique<FakeHost>();
        QVERIFY(m_fake->ok());
        m_client = std::make_unique<Taos::Client>(hostOptions(m_fake->url()));
        m_client->setBearerToken(u"test-token"_s);
        m_plan = std::make_unique<UpdatePlan>();
        m_plan->setClient(m_client.get());
        m_plan->setPollMs(80, 60);
        server({{"preview", preview(three())}});
    }
    void cleanup()
    {
        m_plan.reset();
        m_client.reset();
        m_fake.reset();
    }

    void before_an_update_each_machine_says_its_version_and_its_turn()
    {
        server({{"preview", preview(three(), {"attic", "shed"})}});
        QVERIFY(open());
        QCOMPARE(m_plan->title(), u"Update for 3 machines"_s);
        QCOMPARE(m_plan->hint(), u"From 28 December to 30 December. One after the other, the controller first; it is away for about a minute."_s);
        const QVariantList r = m_plan->rows();
        QCOMPARE(r.size(), 5);
        QCOMPARE(at(r, 0, "word"), u"First"_s);
        QCOMPARE(at(r, 1, "word"), u"Then"_s);
        QCOMPARE(at(r, 2, "word"), u"Last"_s);   // the last machine, whatever rows follow
        QCOMPARE(at(r, 1, "note"), u"Version of 28 December"_s);   // not known whether it needs it: not "Up to date"
        QCOMPARE(at(r, 2, "note"), u"Up to date"_s);
        QCOMPARE(at(r, 3, "note"), u"Not paired yet: attic, shed"_s);
        QCOMPARE(at(r, 3, "word"), QString());
        QCOMPARE(at(r, 4, "name"), u"Your phone"_s);
        QCOMPARE(at(r, 4, "note"), u"Updates through its own updater, not from here."_s);
    }
    void one_computer_has_no_turn()
    {
        server({{"preview", preview({device(u"c1"_s, u"pi"_s)})}});
        QVERIFY(open());
        QCOMPARE(m_plan->title(), u"Update for this computer"_s);
        QCOMPARE(at(m_plan->rows(), 0, "word"), QString());
    }
    void nothing_to_do_says_so_and_is_not_asked_again()
    {
        server({{"preview", preview({device(u"c1"_s, u"pi"_s, {{"needed", false}})})}});
        QVERIFY(open());
        QCOMPARE(m_plan->title(), u"Everything is up to date"_s);
        QVERIFY(!m_plan->anyNeeded());
        QVERIFY(m_plan->hint().isEmpty());
        QTest::qWait(300);
        QCOMPARE(looks(), 1);
    }
    void a_running_update_is_followed_only_while_the_page_is_seen()
    {
        server({{"plan", plan(u"running"_s, {machine(u"c1"_s, u"pi"_s, u"done"_s), machine(u"w1"_s, u"office"_s, u"updating"_s),
                                             machine(u"w2"_s, u"studio"_s, u"waits until it is on"_s), machine(u"w3"_s, u"attic"_s, u"waiting"_s)})}});
        QVERIFY(open());
        QCOMPARE(m_plan->title(), u"Updating, 1 of 4 done"_s);
        QCOMPARE(m_plan->progress(), 1.5 / 4);
        const QVariantList r = m_plan->rows();
        QCOMPARE(at(r, 0, "word"), u"Done"_s);
        QCOMPARE(at(r, 1, "word"), u"Updating"_s);
        QCOMPARE(at(r, 2, "note"), u"Follows when it is back on"_s);
        QVERIFY(!r.at(1).toMap().value(u"canRetry"_s).toBool());
        QVERIFY(waitFor([&] { return looks() >= 3; }));
        m_plan->setActive(false);
        QTest::qWait(150);
        const int then = looks();
        QTest::qWait(300);
        QCOMPARE(looks(), then);
    }
    void a_machine_that_needs_a_person_pauses_it()
    {
        server({{"plan", plan(u"paused"_s, {machine(u"c1"_s, u"pi"_s, u"failed"_s, u"No room left."_s, true),
                                            machine(u"w1"_s, u"office"_s, u"failed"_s, u"Gone."_s), machine(u"w2"_s, u"studio"_s, u"waiting"_s)})}});
        QVERIFY(open());
        QCOMPARE(m_plan->title(), u"Paused at pi"_s);
        const QVariantList r = m_plan->rows();
        QCOMPARE(at(r, 0, "word"), u"Went back"_s);
        QCOMPARE(at(r, 0, "note"), u"It did not come back healthy, so it runs its earlier version again.\nNo room left."_s);
        QVERIFY(r.at(0).toMap().value(u"canRetry"_s).toBool());
        QVERIFY(!r.at(0).toMap().value(u"canLeaveOut"_s).toBool());   // never without the controller
        QCOMPARE(at(r, 1, "note"), u"It is not known which version it runs.\nGone."_s);
        QVERIFY(r.at(1).toMap().value(u"canLeaveOut"_s).toBool());
        m_plan->retry(u"c1"_s);
        QVERIFY(idle());
        m_plan->leaveOut(u"w1"_s);
        QVERIFY(idle());
        QCOMPARE(sent(u"POST"_s, kPlan + u"/retry"_s), (QJsonArray{QJsonObject{{"device", "c1"}}}));
        QCOMPARE(sent(u"POST"_s, kPlan + u"/leave-out"_s), (QJsonArray{QJsonObject{{"device", "w1"}}}));
    }
    void a_press_while_it_looks_is_sent_and_the_late_look_changes_nothing()
    {
        QVERIFY(open());
        server({{"get_delay_ms", 500}});
        m_plan->check();
        QVERIFY(waitFor([&] { return looks() == 2; }));   // it is out, its answer still says: no plan
        m_plan->askStart();
        QVERIFY(m_plan->busy());
        QVERIFY(waitFor([&] { return m_plan->going(); }));
        QCOMPARE(sent(u"POST"_s, kPlan).size(), 1);
        bool lost = false;
        connect(m_plan.get(), &UpdatePlan::changed, this, [&] { lost = lost || !m_plan->going(); });
        QTest::qWait(700);
        QVERIFY(!lost);
    }
    void looking_does_not_make_the_buttons_flicker()
    {
        server({{"plan", plan(u"running"_s, {machine(u"c1"_s, u"pi"_s, u"updating"_s)})}});
        QVERIFY(open());
        bool busy = false;
        connect(m_plan.get(), &UpdatePlan::changed, this, [&] { busy = busy || m_plan->busy() || m_plan->checking(); });
        const int n = looks();
        QVERIFY(waitFor([&] { return looks() >= n + 3; }));
        QVERIFY(!busy);
    }
    void two_quick_presses_send_one()
    {
        QVERIFY(open());
        server({{"delay_ms", 150}});
        m_plan->askStart();
        m_plan->askStart();
        QVERIFY(idle());
        QCOMPARE(sent(u"POST"_s, kPlan).size(), 1);
    }
    void the_controller_goes_away_and_comes_back()
    {
        server({{"plan", plan(u"running"_s, {machine(u"c1"_s, u"pi"_s, u"updating"_s)})}});
        QVERIFY(open());
        server({{"get_status", 503}});
        QVERIFY(waitFor([&] { return m_plan->phase() == u"restarting"; }));
        QCOMPARE(m_plan->rows().size(), 2);   // what was known stays
        server({{"get_status", 200}});
        QVERIFY(waitFor([&] { return m_plan->phase() == u"ready"; }));
        m_plan->setLostAfterMs(100);
        server({{"get_status", 503}});
        QVERIFY(waitFor([&] { return m_plan->phase() == u"lost"; }));
        server({{"get_status", 200}});
        m_plan->check();
        QVERIFY(waitFor([&] { return m_plan->phase() == u"ready"; }));
    }
    void a_first_look_that_fails_is_repeated_but_not_on_an_older_controller()
    {
        server({{"get_status", 503}});
        m_plan->setActive(true);
        QVERIFY(waitFor([&] { return looks() >= 2; }));
        QVERIFY(!m_plan->known());
        server({{"get_status", 200}});
        QVERIFY(waitFor([&] { return m_plan->known(); }));
        UpdatePlan old;
        old.setClient(m_client.get());
        old.setPollMs(50, 50);
        server({{"get_status", 404}, {"reset_calls", true}});
        old.setActive(true);
        QVERIFY(waitFor([&] { return old.phase() == u"unavailable"; }));
        QTest::qWait(250);
        QCOMPARE(looks(), 1);
    }
    void a_refusal_is_shown_in_the_controllers_words()
    {
        QVERIFY(open());
        server({{"post_status", 409}, {"post_error", "An update is already running."}});
        m_plan->askStart();
        QVERIFY(idle());
        QCOMPARE(m_plan->error(), u"An update is already running."_s);
        server({{"post_status", 200}, {"admin", false}});
        m_plan->askStart();
        QVERIFY(idle());
        QCOMPARE(m_plan->error(), u"Only an administrator can do this."_s);
    }

    // ------------------------------------------------------------------------------------------------ the card

    void the_card()
    {
        Rig rig;
        UpdatePlan *p = rig.ctx->updatePlan();
        p->setClient(m_client.get());
        p->setPollMs(80, 60);
        Taos::Session session{hostOptions(m_fake->url())};
        Taos::AppContext context(&session, u"my.taos.settings"_s);
        context.setStyle(rig.ctx->style());
        QQmlEngine engine;
        context.setEngine(&engine);
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        QQmlComponent c(&engine);
        c.setData("import QtQuick\nimport \".\"\nWindow { id: w; width: 760; height: 900; visible: true; property var admin: undefined\n"
                  "    EverythingCard { objectName: \"card\"; width: w.width; signedIn: true; admin: w.admin } }\n",
                  QUrl(u"qrc:/my.taos.settings/probe.qml"_s));
        std::unique_ptr<QObject> root(c.create());
        QVERIFY2(root, qPrintable(c.errorString()));
        auto *w = qobject_cast<QQuickWindow *>(root.get());
        const auto item = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };
        const auto reads = [&](const QString &words) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString().contains(words); }) != nullptr;
        };
        const auto press = [&](const QString &name) {
            // the layout moves a button that has just appeared only with the next frame
            QPoint at;
            if (!waitFor([&] {
                    QQuickItem *b = item(name);
                    if (!b || !b->isEnabled())
                        return false;
                    const QPoint was = std::exchange(at, b->mapToScene(QPointF(b->width() / 2, b->height() / 2)).toPoint());
                    return was == at && QRect(QPoint(), w->size()).contains(at);
                }))
                return false;
            QTest::mouseClick(w, Qt::LeftButton, {}, at);
            return true;
        };
        QVERIFY(QTest::qWaitForWindowExposed(w));

        // not known yet who this is: no buttons, and no claim
        QVERIFY(waitFor([&] { return reads(u"Update for 3 machines"_s); }));
        QVERIFY(reads(u"Updates through its own updater, not from here."_s));
        QVERIFY(!item(u"planStart"_s) && !item(u"planCheck"_s) && !item(u"planMembers"_s));
        root->setProperty("admin", false);
        QVERIFY(waitFor([&] { return item(u"planMembers"_s); }));
        QVERIFY(!item(u"planStart"_s));
        root->setProperty("admin", true);
        QVERIFY(waitFor([&] { return item(u"planStart"_s) && item(u"planCheck"_s) && !item(u"planMembers"_s); }));

        // the controller asks first: Escape starts nothing, the second time the answer is yes
        server({{"old_workers_first", true}});
        auto *sheet = w->findChild<QObject *>(u"confirmSheet"_s);
        QVERIFY(sheet);
        QVERIFY(press(u"planStart"_s));
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !sheet->property("visible").toBool() && !p->confirmOld(); }));
        QVERIFY(!p->going());
        server({{"old_workers_first", true}});
        QVERIFY(press(u"planStart"_s));
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return p->going() && !sheet->property("visible").toBool(); }));
        const QJsonArray asked = sent(u"POST"_s, kPlan);
        QCOMPARE(asked.size(), 3);
        QCOMPARE(asked.at(2)["accept_old_workers_not_served"].toBool(), true);

        // paused: the buttons stand at the machine, the focus stays while the list is read again
        server({{"plan", plan(u"paused"_s, {machine(u"c1"_s, u"pi"_s, u"done"_s), machine(u"w1"_s, u"office"_s, u"failed"_s, u"Gone."_s)})}});
        QVERIFY(waitFor([&] { return item(u"retry-w1"_s) && item(u"leave-w1"_s) && item(u"planStop"_s); }));
        QVERIFY(!item(u"retry-c1"_s));
        item(u"leave-w1"_s)->forceActiveFocus();
        const int n = looks();
        QVERIFY(waitFor([&] { return looks() >= n + 3; }));
        QCOMPARE(w->activeFocusItem(), item(u"leave-w1"_s));
        QVERIFY(press(u"leave-w1"_s));
        QVERIFY(waitFor([&] { return sent(u"POST"_s, kPlan + u"/leave-out"_s).size() == 1; }));
        root->setProperty("admin", false);
        QVERIFY(waitFor([&] { return !item(u"retry-w1"_s) && !item(u"planStop"_s); }));

        // narrow: nothing sticks out at the side
        root->setProperty("admin", true);
        w->resize(320, 900);
        QVERIFY(waitFor([&] { return item(u"leave-w1"_s) && item(u"card"_s)->width() <= 320; }));
        QTest::qWait(100);
        for (QQuickItem *i : findItems(w->contentItem(), [](QQuickItem *i) { return i->isVisible() && !i->property("text").toString().isEmpty(); }))
            QVERIFY2(i->mapToScene(QPointF(i->width(), 0)).x() <= 320.5, qPrintable(i->property("text").toString()));

        // an older controller: no card
        server({{"get_status", 404}});
        p->check();
        QVERIFY(waitFor([&] { return !item(u"card"_s); }));
        p->setClient(nullptr);
    }
};

QTEST_MAIN(TstUpdatePlan)
#include "tst_updateplan.moc"

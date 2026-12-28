// SPDX-License-Identifier: AGPL-3.0-or-later
// The Projects engine against the fake controller (REST and the project event stream through the Rust client).
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QSettings>
#include <QTemporaryDir>

#include "apphost.h"
#include "boardcache.h"
#include "boardengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
} // namespace

class TstProjectsEngine : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonArray reqs() { return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"reqs"_s).toArray(); }
    int countReqs(const QString &method, const QString &pathEnd)
    {
        int n = 0;
        for (const QJsonValue &v : reqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == method && o.value(u"path"_s).toString().endsWith(pathEnd))
                ++n;
        }
        return n;
    }
    int streamTotal() { return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"stream_total"_s).toInt(); }
    bool loaded(BoardEngine &e) { return e.state() == u"ready"_s && !e.loading() && e.readyCount() > 0 && e.live(); }
    QString firstId(CardModel *m) { return m->idAt(0); }
    QString titleOf(BoardEngine &e, const QString &id) { return e.cardInfo(id).value(u"title"_s).toString(); }
    void elsewhere(const QString &id, const QJsonObject &patch, bool silent)
    {
        control({{u"act"_s, u"update"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"patch"_s, patch}, {u"silent"_s, silent}});
    }
    // Asks for the whole board again and holds the answer back. `marker` is changed without a word just before, so the
    // answer carries it: when its new title shows, the late answer has been applied.
    void askLate(BoardEngine &e, const QString &marker, const QString &path = u"/prj-taos/tasks"_s, int times = 1)
    {
        elsewhere(marker, {{u"title"_s, u"the late answer"_s}}, true);
        const int before = countReqs(u"GET"_s, path.section(u'?', 0, 0));
        control({{u"hold"_s, QJsonObject{{u"path"_s, path}, {u"ms"_s, 2000}, {u"times"_s, times}}}});
        e.refresh();
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, path.section(u'?', 0, 0)) >= before + times; }));
        QTest::qWait(200); // the answer is taken, and held
        QVERIFY(titleOf(e, marker) != u"the late answer"_s);
    }
    bool lateArrived(BoardEngine &e, const QString &marker)
    {
        return waitFor([&] { return titleOf(e, marker) == u"the late answer"_s; });
    }
    bool heldBy(BoardEngine &e, const QString &id, const QString &who)
    {
        return e.cardInfo(id).value(u"holder"_s).toString() == who && !e.cardInfo(id).value(u"pending"_s).toBool();
    }
    bool bodyIs(BoardEngine &e, const QString &id, const QString &body)
    {
        return e.cardInfo(id).value(u"body"_s).toString() == body && !e.cardInfo(id).value(u"pending"_s).toBool();
    }
    bool openBoard(BoardEngine &e)
    {
        e.setRunning(true);
        const bool ok = waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); });
        QTest::qWait(500); // the reads that follow a first load are done
        return ok;
    }

private:
    // ---- Hide finished: remembered per project, counts stay true -------------------------------------
    QString hideFile() { return m_cache.path() + u"/hide-finished.ini"_s; }
    QString savedHide(const QString &project)
    {
        QSettings s(hideFile(), QSettings::IniFormat);
        return s.value(u"hide/"_s + project, u"<unset>"_s).toString();
    }
    void forgetHide() { QFile::remove(hideFile()); }
    void settled() { QTest::qWait(80); }   // setHideFinished rebuilds 25 ms later


private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"delay_ms"_s, 0}, {u"hold"_s, QJsonValue()}, {u"forbid"_s, QJsonArray()}});
        BoardCache::clear();
        QFile::remove(m_cache.path() + u"/hide-finished.ini"_s);   // each test starts with Hide finished off
    }

    void initial_load_counts_order_and_budget()
    {
        BoardEngine e;
        QElapsedTimer t;
        t.start();
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.state() == u"ready"_s && e.totalCount() == 2822; }));
        QVERIFY2(t.elapsed() < 3000, qPrintable(u"first usable board took %1 ms"_s.arg(t.elapsed())));
        QCOMPARE(e.selectedProjectId(), u"prj-taos"_s); // the first project opens
        QCOMPARE(e.readyCount(), 257);
        QCOMPARE(e.progressCount(), 5);
        QCOMPARE(e.doneCount(), 2518);   // the true total, not the loaded window
        QCOMPARE(e.doneShown(), 50);     // Done shows the newest 50
        QCOMPARE(e.trayCount(), 42);
        QCOMPARE(e.quarantinedCount(), 42);
        // Ready is ordered by priority then age
        auto *r = e.readyModelPtr();
        int last = 99;
        for (int i = 0; i < r->count(); ++i) {
            const int p = r->data(r->index(i), CardModel::PriorityRole).toInt();
            QVERIFY(p <= last);
            last = p;
        }
        e.loadMoreDone();
        QCOMPARE(e.doneShown(), 100);
        QVERIFY(e.currentUserId() == u"usr_1"_s || waitFor([&] { return e.currentUserId() == u"usr_1"_s; }));
        // the sidebar counts of the other project come from the aggregate route
        QVERIFY(waitFor([&] {
            for (const auto &row : e.projectModel()->rows())
                if (row.id == u"prj-site"_s && row.ready == 6 && row.progress == 2) return true;
            return false;
        }));
    }
    void sse_taskClaimedMovesCard_withNoRefetch()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        QTest::qWait(300);
        const int fetches = countReqs(u"GET"_s, u"/prj-taos/tasks"_s);
        const QString id = firstId(e.readyModelPtr());
        const int ready = e.readyCount(), prog = e.progressCount();
        control({{u"act"_s, u"claim"_s}, {u"task_id"_s, id}, {u"actor"_s, u"newcomer-dev"_s}});
        QVERIFY(waitFor([&] { return e.progressCount() == prog + 1 && e.readyCount() == ready - 1; }));
        QCOMPARE(e.progressModelPtr()->indexOfId(id) >= 0, true);
        QCOMPARE(e.cardInfo(id).value(u"holder"_s).toString(), u"newcomer-dev"_s);
        QCOMPARE(countReqs(u"GET"_s, u"/prj-taos/tasks"_s), fetches); // the move came from the event alone
        // a card created elsewhere appears, marked new
        control({{u"act"_s, u"create"_s}, {u"title"_s, u"Fresh from elsewhere"_s}});
        QVERIFY(waitFor([&] { return e.readyCount() == ready; }));
        // a close elsewhere
        const QString inprog = firstId(e.progressModelPtr());
        control({{u"act"_s, u"close"_s}, {u"task_id"_s, inprog}, {u"actor"_s, u"hognek"_s}});
        QVERIFY(waitFor([&] { return e.doneModelPtr()->indexOfId(inprog) == 0; })); // newest done is first
    }
    void stream_drop_then_reconnect_refetches_and_reports_changes()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        QTest::qWait(300);
        const int fetches = countReqs(u"GET"_s, u"/prj-taos/tasks"_s);
        const int streams = streamTotal();
        const QString id = firstId(e.readyModelPtr());
        control({{u"drop"_s, true}});
        control({{u"act"_s, u"close"_s}, {u"task_id"_s, id}, {u"actor"_s, u"hognek"_s}, {u"silent"_s, true}}); // missed by the stream: no event
        QVERIFY(waitFor([&] { return streamTotal() > streams && e.live(); }));
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, u"/prj-taos/tasks"_s) > fetches; }));
        QVERIFY(waitFor([&] { return e.doneModelPtr()->indexOfId(id) >= 0; }));
        QVERIFY(e.changedAway() >= 1);
        e.dismissChangedAway();
        QCOMPARE(e.changedAway(), 0);
    }
    void optimistic_claim_moves_at_once_and_rolls_back_with_words()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString id = firstId(e.readyModelPtr());
        QSignalSpy refused(&e, &BoardEngine::actionRefused);
        control({{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"already claimed"_s}, {u"path"_s, u"/claim"_s}}}});
        e.claim(id);
        // the tile moved at once, with a pending mark
        QVERIFY(e.progressModelPtr()->indexOfId(id) >= 0);
        QCOMPARE(e.cardInfo(id).value(u"pending"_s).toBool(), true);
        QVERIFY(waitFor([&] { return refused.count() == 1; }));
        QVERIFY(waitFor([&] { return e.readyModelPtr()->indexOfId(id) >= 0; }));      // put back
        QVERIFY(e.progressModelPtr()->indexOfId(id) < 0);
        QVERIFY(e.cardInfo(id).value(u"error"_s).toString().contains(u"already"_s, Qt::CaseInsensitive));
        QCOMPARE(e.cardInfo(id).value(u"pending"_s).toBool(), false);
        // and a real claim sticks, as the person
        const QString id2 = firstId(e.readyModelPtr());
        e.claim(id2);
        QVERIFY(waitFor([&] { return e.cardInfo(id2).value(u"holder"_s).toString() == u"usr_1"_s && !e.cardInfo(id2).value(u"pending"_s).toBool(); }));
        QVERIFY(waitFor([&] { return e.progressModelPtr()->indexOfId(id2) >= 0; }));
    }
    // The read a refusal asks for can be answered after a newer action on the same card has finished: under load
    // that left a claimed card without its holder for good.
    void a_late_read_of_a_card_does_not_undo_a_newer_claim()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString id = firstId(e.readyModelPtr());
        QSignalSpy refused(&e, &BoardEngine::actionRefused);
        control({{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"already claimed"_s}, {u"path"_s, u"/claim"_s}}},
                 {u"hold"_s, QJsonObject{{u"path"_s, u"/tasks/"_s + id}, {u"ms"_s, 1500}}}});
        e.claim(id);
        QVERIFY(waitFor([&] { return refused.count() == 1 && countReqs(u"GET"_s, id) == 1; }));
        QTest::qWait(200); // the fake has taken its picture of the card, and holds it
        e.claim(id);
        const auto mine = [&] { return e.cardInfo(id).value(u"holder"_s).toString() == u"usr_1"_s && !e.cardInfo(id).value(u"pending"_s).toBool(); };
        QVERIFY(waitFor(mine));
        QTest::qWait(2000); // the late answer has arrived
        QVERIFY(mine());
        QVERIFY(e.progressModelPtr()->indexOfId(id) >= 0);
        QVERIFY(e.cardInfo(id).value(u"error"_s).toString().isEmpty());
    }

    // the same, for a read asked while the change was still on its way: something else was heard about the card
    void a_read_asked_during_a_claim_does_not_undo_it()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString id = firstId(e.readyModelPtr());
        control({{u"delay_ms"_s, 1000}});
        e.claim(id);
        QVERIFY(waitFor([&] { return countReqs(u"POST"_s, id + u"/claim"_s) == 1; }));
        control({{u"delay_ms"_s, 0}, {u"hold"_s, QJsonObject{{u"path"_s, u"/tasks/"_s + id}, {u"ms"_s, 2000}}}});
        control({{u"project_id"_s, u"prj-taos"_s},
                 {u"event"_s, QJsonObject{{u"kind"_s, u"task.touched"_s}, {u"payload"_s, QJsonObject{{u"id"_s, id}}}}}});
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, id) == 1; }));
        const auto mine = [&] { return e.cardInfo(id).value(u"holder"_s).toString() == u"usr_1"_s && !e.cardInfo(id).value(u"pending"_s).toBool(); };
        QVERIFY(waitFor(mine));
        QTest::qWait(2000); // the late answer has arrived
        QVERIFY(mine());
    }

    // ---- a read of the whole board that arrives after a change ------------------------------
    void a_late_board_does_not_undo_a_claim()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker);
        e.claim(id);
        QVERIFY(waitFor([&] { return heldBy(e, id, u"usr_1"_s); }));
        QVERIFY(lateArrived(e, marker));
        QVERIFY(heldBy(e, id, u"usr_1"_s));
        QVERIFY(e.progressModelPtr()->indexOfId(id) >= 0);
        QCOMPARE(e.changedAway(), 1); // the marker, not the person's own claim
    }
    void a_late_board_does_not_drop_a_new_card()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString marker = e.readyModelPtr()->idAt(0);
        QString made;
        connect(&e, &BoardEngine::cardCreated, &e, [&](const QString &c) { made = c; });
        askLate(e, marker);
        e.createCard(u"made meanwhile"_s, u"text"_s, {}, 1);
        QVERIFY(waitFor([&] { return !made.isEmpty(); }));
        QVERIFY(lateArrived(e, marker));
        QCOMPARE(titleOf(e, made), u"made meanwhile"_s);
        QVERIFY(e.readyModelPtr()->indexOfId(made) >= 0);
    }
    void a_late_board_does_not_undo_an_edit()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker);
        e.updateCard(id, {{u"body"_s, u"my new text"_s}});
        QVERIFY(waitFor([&] { return bodyIs(e, id, u"my new text"_s); }));
        QVERIFY(lateArrived(e, marker));
        QVERIFY(bodyIs(e, id, u"my new text"_s));
    }
    void a_late_board_does_not_undo_what_an_event_said()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker);
        elsewhere(id, {{u"body"_s, u"their new text"_s}}, false);
        QVERIFY(waitFor([&] { return bodyIs(e, id, u"their new text"_s); }));
        QVERIFY(lateArrived(e, marker));
        QVERIFY(bodyIs(e, id, u"their new text"_s));
    }
    void a_late_board_does_not_undo_what_a_later_read_said()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker);
        elsewhere(id, {{u"body"_s, u"their new text"_s}}, true);
        control({{u"project_id"_s, u"prj-taos"_s},
                 {u"event"_s, QJsonObject{{u"kind"_s, u"task.touched"_s}, {u"payload"_s, QJsonObject{{u"id"_s, id}}}}}});
        QVERIFY(waitFor([&] { return bodyIs(e, id, u"their new text"_s); }));
        QVERIFY(lateArrived(e, marker));
        QVERIFY(bodyIs(e, id, u"their new text"_s));
    }
    void a_late_board_keeps_the_words_of_a_refusal()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker);
        control({{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"already claimed"_s}, {u"path"_s, u"/claim"_s}}}});
        const auto words = [&] { return e.cardInfo(id).value(u"error"_s).toString().contains(u"already"_s, Qt::CaseInsensitive); };
        e.claim(id);
        QVERIFY(waitFor(words));
        QVERIFY(lateArrived(e, marker));
        QTest::qWait(500);
        QVERIFY(words());
    }
    void a_late_my_work_read_does_not_undo_an_edit()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        e.selectProject(u"__mine__"_s);
        QVERIFY(waitFor([&] { return e.myWork() && e.state() == u"ready"_s && e.readyModelPtr()->count() > 1; }));
        QTest::qWait(500);
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker, u"aggregate?status=open"_s, 2); // one of the two is the sidebar's count
        e.updateCard(id, {{u"body"_s, u"my new text"_s}});
        QVERIFY(waitFor([&] { return bodyIs(e, id, u"my new text"_s); }));
        QVERIFY(lateArrived(e, marker));
        QVERIFY(bodyIs(e, id, u"my new text"_s));
    }
    void a_card_gone_on_the_controller_still_goes()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        QString made;
        connect(&e, &BoardEngine::cardCreated, &e, [&](const QString &c) { made = c; });
        e.createCard(u"short lived"_s, {}, {}, 1);
        QVERIFY(waitFor([&] { return !made.isEmpty(); }));
        QTest::qWait(300);
        control({{u"act"_s, u"delete"_s}, {u"task_id"_s, made}});
        e.refresh();
        QVERIFY(waitFor([&] { return e.cardInfo(made).isEmpty(); }));
    }
    void a_new_card_removed_while_the_board_was_on_its_way_goes_too()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString marker = e.readyModelPtr()->idAt(0);
        QString made;
        connect(&e, &BoardEngine::cardCreated, &e, [&](const QString &c) { made = c; });
        askLate(e, marker);
        e.createCard(u"short lived"_s, {}, {}, 1);
        QVERIFY(waitFor([&] { return !made.isEmpty(); }));
        control({{u"act"_s, u"delete"_s}, {u"task_id"_s, made}});
        QVERIFY(lateArrived(e, marker));
        QVERIFY(waitFor([&] { return e.cardInfo(made).isEmpty(); }));
    }
    void the_cache_holds_the_merged_cards()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        askLate(e, marker);
        e.claim(id);
        QVERIFY(waitFor([&] { return heldBy(e, id, u"usr_1"_s); }));
        QVERIFY(lateArrived(e, marker));
        QJsonArray rows;
        double at = 0;
        QVERIFY(BoardCache::read(u"prj-taos"_s, &rows, &at));
        QString holder, title;
        for (const QJsonValue &v : rows) {
            const QJsonObject o = v.toObject();
            if (o.value(u"id"_s) == id)
                holder = o.value(u"claimed_by"_s).toString();
            if (o.value(u"id"_s) == marker)
                title = o.value(u"title"_s).toString();
        }
        QCOMPARE(holder, u"usr_1"_s);
        QCOMPARE(title, u"the late answer"_s); // the rest is the answer
    }
    void the_persons_own_change_is_not_counted_as_changed_while_away()
    {
        BoardEngine e;
        QVERIFY(openBoard(e));
        const QString id = e.readyModelPtr()->idAt(0), marker = e.readyModelPtr()->idAt(1);
        e.claim(id);
        QVERIFY(waitFor([&] { return heldBy(e, id, u"usr_1"_s); }));
        // its own event, heard after the answer to the claim: stamped a moment later than the card itself
        control({{u"project_id"_s, u"prj-taos"_s},
                 {u"event"_s, QJsonObject{{u"kind"_s, u"task.claimed"_s},
                                          {u"payload"_s, QJsonObject{{u"id"_s, id}, {u"claimed_by"_s, u"usr_1"_s}}}}}});
        QTest::qWait(500);
        elsewhere(marker, {{u"title"_s, u"the late answer"_s}}, true);
        e.refresh();
        QVERIFY(lateArrived(e, marker));
        QCOMPARE(e.changedAway(), 1);
    }

    // ---- an answer that arrives after sign-out reaches nobody --------------------------------
    void a_late_answer_about_who_is_signed_in_is_dropped()
    {
        m_fake->config({{u"delay_ms"_s, 1500}, {u"delay_path"_s, u"/auth/me"_s}});
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.state() == u"ready"_s; }));
        QCOMPARE(e.currentUserId(), QString());
        e.setRunning(false);
        QTest::qWait(2500);
        m_fake->config({{u"delay_ms"_s, 0}, {u"delay_path"_s, u"/"_s}});
        QCOMPARE(e.currentUserId(), QString());
    }
    void a_late_first_count_asks_for_nothing_more()
    {
        control({{u"delay_ms"_s, 800}});
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, u"/tasks/aggregate"_s) == 1; }));
        e.setRunning(false);
        QTest::qWait(1800);
        QCOMPARE(countReqs(u"GET"_s, u"/tasks/aggregate"_s), 1);
    }
    void a_late_second_count_does_not_overwrite_the_next_sessions_counts()
    {
        QString other; // a ready card of a project that is not the one that opens
        {
            BoardEngine e;
            e.setRunning(true);
            QVERIFY(waitFor([&] { return loaded(e); }));
            e.selectProject(u"prj-site"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-site"_s && loaded(e); }));
            other = firstId(e.readyModelPtr());
        }
        BoardCache::clear();
        control({{u"seed"_s, true}, {u"hold"_s, QJsonObject{{u"path"_s, u"status=claimed"_s}, {u"ms"_s, 2000}}}});
        BoardEngine e;
        const auto progress = [&] {
            for (const ProjectModel::Row &row : e.projectModel()->rows())
                if (row.id == u"prj-site"_s)
                    return row.progress;
            return -1;
        };
        e.setRunning(true);
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, u"/tasks/aggregate"_s) == 2; }));
        QTest::qWait(200); // the old count is taken, and held
        e.setRunning(false);
        control({{u"act"_s, u"claim"_s}, {u"project_id"_s, u"prj-site"_s}, {u"task_id"_s, other}, {u"actor"_s, u"usr_1"_s}});
        e.setRunning(true);
        QVERIFY(waitFor([&] { return progress() >= 0; }));
        const int now = progress();
        QTest::qWait(2500);
        QCOMPARE(progress(), now);
    }
    void a_late_refused_comment_or_checklist_item_says_nothing_data()
    {
        QTest::addColumn<bool>("comment");
        QTest::newRow("comment") << true;
        QTest::newRow("checklist") << false;
    }
    void a_late_refused_comment_or_checklist_item_says_nothing()
    {
        QFETCH(bool, comment);
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        e.selectCard(firstId(e.readyModelPtr()));
        QTest::qWait(600); // its detail has arrived
        control({{u"delay_ms"_s, 1000}, {u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"no"_s},
                                                                    {u"path"_s, comment ? u"/comments"_s : u"/checklist-items"_s}}}});
        const int before = countReqs(u"POST"_s, comment ? u"/comments"_s : u"/checklist-items"_s);
        comment ? e.addComment(u"one"_s) : e.addChecklistItem(u"one"_s);
        QVERIFY(waitFor([&] { return countReqs(u"POST"_s, comment ? u"/comments"_s : u"/checklist-items"_s) == before + 1; }));
        e.setRunning(false);
        QTest::qWait(2000);
        QCOMPARE(e.actionError(), QString());
    }
    void leaving_my_work_with_nowhere_to_go_back_to_opens_the_first_project()
    {
        BoardEngine e;
        e.applyArguments({u"--project"_s, u"__mine__"_s});
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.myWork() && e.state() == u"ready"_s; }));
        e.selectProject(QString());
        QCOMPARE(e.selectedProjectId(), u"prj-taos"_s);
        for (const QJsonValue &v : reqs())
            QVERIFY(!v.toObject().value(u"path"_s).toString().contains(u"/api/projects//"_s));
    }
    void moves_close_reopen_and_unquarantine_call_the_right_routes()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString done = firstId(e.doneModelPtr());
        e.moveCard(done, u"ready"_s); // reopen: allowed (the web board blocks it)
        QVERIFY(waitFor([&] { return e.readyModelPtr()->indexOfId(done) >= 0 && !e.cardInfo(done).value(u"pending"_s).toBool(); }));
        QVERIFY(countReqs(u"POST"_s, u"/reopen"_s) >= 1);
        e.close(done);
        QVERIFY(waitFor([&] { return e.doneModelPtr()->indexOfId(done) == 0 && !e.cardInfo(done).value(u"pending"_s).toBool(); }));
        const QString q = firstId(e.trayModelPtr());
        e.moveCard(q, u"ready"_s);
        QVERIFY(waitFor([&] { return e.readyModelPtr()->indexOfId(q) >= 0 && !e.cardInfo(q).value(u"pending"_s).toBool(); }));
        QVERIFY(countReqs(u"POST"_s, u"/unquarantine"_s) >= 1);
        // a refused move: quarantined cards do not go straight to In progress
        const QString q2 = firstId(e.trayModelPtr());
        e.moveCard(q2, u"inprogress"_s);
        QVERIFY(e.cardInfo(q2).value(u"error"_s).toString().contains(u"quarantine"_s));
        QCOMPARE(countReqs(u"POST"_s, u"/claim"_s), 0);
    }
    void create_update_comment_and_detail()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        QSignalSpy created(&e, &BoardEngine::cardCreated);
        e.createCard(u"A brand new card"_s, u"With a body"_s, {u"ui"_s}, 2);
        QVERIFY(waitFor([&] { return created.count() == 1; }));
        const QString id = created.first().first().toString();
        QCOMPARE(e.cardInfo(id).value(u"title"_s).toString(), u"A brand new card"_s);
        QVERIFY(e.readyModelPtr()->indexOfId(id) >= 0);
        e.updateCard(id, {{u"title"_s, u"Renamed"_s}, {u"priority"_s, 3}});
        QCOMPARE(e.cardInfo(id).value(u"title"_s).toString(), u"Renamed"_s); // at once
        QVERIFY(waitFor([&] { return countReqs(u"PATCH"_s, id) >= 1; }));
        // an empty title is refused in the controller's words and nothing changes
        e.updateCard(id, {{u"title"_s, u""_s}});
        QVERIFY(waitFor([&] { return !e.actionError().isEmpty(); }));
        QCOMPARE(e.cardInfo(id).value(u"title"_s).toString(), u"Renamed"_s);
        e.clearActionError();
        // the seeded card with comments and a checklist
        const QString seeded = [&] {
            const QJsonObject st = QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object();
            Q_UNUSED(st)
            for (int i = 0; i < e.readyModelPtr()->count(); ++i)
                if (e.readyModelPtr()->data(e.readyModelPtr()->index(i), CardModel::CommentsRole).toInt() >= 0)
                    return e.readyModelPtr()->idAt(i);
            return QString();
        }();
        Q_UNUSED(seeded)
        e.selectCard(id);
        e.addComment(u"First thoughts"_s);
        QVERIFY(waitFor([&] { return e.comments().size() == 1; }));
        QCOMPARE(e.comments().first().toMap().value(u"body"_s).toString(), u"First thoughts"_s);
        QCOMPARE(e.comments().first().toMap().value(u"mine"_s).toBool(), true);
        e.addChecklistItem(u"Write the test"_s);
        QVERIFY(waitFor([&] { return e.checklist().size() == 1; }));
        QVERIFY(waitFor([&] { return !e.activity().isEmpty(); }));
        // a comment from another actor arrives through the stream
        control({{u"act"_s, u"comment"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"body"_s, u"Looks right"_s}});
        QVERIFY(waitFor([&] { return e.comments().size() == 2; }));
    }
    void edited_elsewhere_is_reported_while_editing()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        const QString id = firstId(e.readyModelPtr());
        e.selectCard(id);
        e.setEditingCardId(id);
        QSignalSpy sp(&e, &BoardEngine::editedElsewhere);
        control({{u"act"_s, u"update"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"patch"_s, QJsonObject{{u"title"_s, u"Theirs"_s}}}});
        QVERIFY(waitFor([&] { return sp.count() == 1; }));
        QCOMPARE(sp.first().at(1).toString(), u"Theirs"_s);
    }
    void filters_search_and_clear()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        const int all = e.readyCount();
        e.toggleLabel(u"ui"_s);
        QVERIFY(e.readyCount() < all && e.readyCount() > 0);
        QCOMPARE(e.activeFilterCount(), 1);
        e.clearFilters();
        QCOMPARE(e.readyCount(), all);
        e.setSearch(u"zzz-nothing-matches"_s);
        QVERIFY(waitFor([&] { return e.readyCount() == 0 && e.progressCount() == 0; }));
        e.clearFilters();
        QVERIFY(waitFor([&] { return e.readyCount() == all; }));
        // lanes by assignee: the three columns inside each lane
        e.setViewMode(u"lanes"_s);
        e.setGroupBy(u"assignee"_s);
        QVERIFY(e.laneModel()->count() > 1);
        e.setViewMode(u"kanban"_s);
        QCOMPARE(e.laneModel()->count(), 0);
    }
    void my_work_forbidden_and_empty_project()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        e.selectProject(u"__mine__"_s);
        QVERIFY(waitFor([&] { return e.myWork() && e.state() == u"ready"_s && e.totalCount() == 5; })); // 4 assigned + 1 held, across projects
        e.selectProject(u"prj-empty"_s);
        QVERIFY(waitFor([&] { return e.state() == u"empty"_s; }));
        QVERIFY(e.actionsEnabled());
        e.selectProject(u"prj-locked"_s);
        QVERIFY(waitFor([&] { return e.state() == u"forbidden"_s; }));
        QVERIFY(e.errorText().contains(u"not a member"_s));
    }
    void unreachable_showsCacheReadOnly()
    {
        {
            BoardEngine warm; // the first run writes the cache
            warm.setRunning(true);
            QVERIFY(waitFor([&] { return loaded(warm); }));
            QVERIFY(waitFor([&] { return QDir(BoardCache::directory()).entryList({u"*.json"_s}).size() >= 1; }));
        }
        const QFileInfo fi(BoardCache::directory() + u"/prj-taos.json"_s);
        QVERIFY(fi.exists());
        QCOMPARE(int(fi.permissions() & (QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ReadOther | QFileDevice::WriteOther)), 0);
        control({{u"unreachable"_s, true}});
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.stale() && e.readyCount() == 257; }, 20000));
        QCOMPARE(e.state(), u"ready"_s);
        QVERIFY(!e.staleSince().isEmpty());
        QVERIFY(!e.actionsEnabled());
        const QString id = firstId(e.readyModelPtr());
        e.claim(id);                                       // refused, with the reason
        QVERIFY(!e.actionError().isEmpty());
        QVERIFY(e.readyModelPtr()->indexOfId(id) >= 0);
        QCOMPARE(e.cardInfo(id).value(u"body"_s).toString().isNull(), false); // bodies stay readable
        e.setSearch(u"Wire"_s);                            // search works over the cache
        QVERIFY(waitFor([&] { return e.readyCount() < 257; }));
        e.clearFilters();
        control({{u"unreachable"_s, false}});
        QVERIFY(waitFor([&] { return !e.stale() && e.live(); }, 40000));
        QVERIFY(e.actionsEnabled());
    }
    void unreachable_without_cache_shows_the_state_card()
    {
        control({{u"unreachable"_s, true}});
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.state() == u"unreachable"_s || e.state() == u"noprojects"_s; }, 20000));
        control({{u"unreachable"_s, false}});
    }

    void switching_project_in_flight_never_lands_cards_on_the_new_board()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString id = firstId(e.readyModelPtr());
        control({{u"delay_ms"_s, 1200}});
        e.claim(id);
        e.createCard(u"Made on the old board"_s);
        QTest::qWait(150); // both requests are at the controller, held back
        control({{u"delay_ms"_s, 0}});
        e.selectProject(u"prj-site"_s);
        QVERIFY(waitFor([&] { return e.state() == u"ready"_s && e.selectedProjectId() == u"prj-site"_s && e.totalCount() == 17; }));
        QTest::qWait(2000); // the replies of the old project arrive now
        QCOMPARE(e.totalCount(), 17);
        QVERIFY(e.cardInfo(id).isEmpty());
    }
    void multistep_move_failure_rolls_back_to_the_confirmed_state()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString done = firstId(e.doneModelPtr());
        QString statusAtRefusal;
        connect(&e, &BoardEngine::actionRefused, this, [&](const QString &id, const QString &) { statusAtRefusal = e.cardInfo(id).value(u"status"_s).toString(); });
        control({{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"already claimed"_s}, {u"path"_s, u"/claim"_s}}}});
        e.moveCard(done, u"inprogress"_s); // reopen works, claim is refused
        QVERIFY(waitFor([&] { return !statusAtRefusal.isEmpty(); }));
        QCOMPARE(statusAtRefusal, u"open"_s); // the reopen is on the controller: not shown as Done again
    }
    void an_edit_is_refused_while_a_move_of_the_same_card_is_pending()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e) && !e.currentUserId().isEmpty(); }));
        const QString id = firstId(e.readyModelPtr());
        const QString title = e.cardInfo(id).value(u"title"_s).toString();
        control({{u"delay_ms"_s, 400}});
        e.claim(id);
        e.updateCard(id, {{u"title"_s, u"Raced"_s}});
        QVERIFY(!e.actionError().isEmpty());
        QCOMPARE(e.cardInfo(id).value(u"title"_s).toString(), title);
        control({{u"delay_ms"_s, 0}});
        QVERIFY(waitFor([&] { return !e.cardInfo(id).value(u"pending"_s).toBool(); }));
        QCOMPARE(countReqs(u"PATCH"_s, id), 0);
    }
    void switching_cards_ends_editing_and_says_so()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        const QString a = firstId(e.readyModelPtr()), b = e.readyModelPtr()->idAt(1);
        e.selectCard(a);
        e.setEditingCardId(a);
        QSignalSpy sp(&e, &BoardEngine::editingChanged);
        e.selectCard(b);
        QVERIFY(e.editingCardId().isEmpty());
        QVERIFY(sp.count() >= 1);
    }
    void edited_elsewhere_is_reported_after_a_reconnect_and_after_an_empty_patch()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        QTest::qWait(300);
        const QString id = firstId(e.readyModelPtr());
        e.selectCard(id);
        e.setEditingCardId(id);
        QSignalSpy sp(&e, &BoardEngine::editedElsewhere);
        const int streams = streamTotal();
        control({{u"drop"_s, true}});
        control({{u"act"_s, u"update"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"silent"_s, true},
                 {u"patch"_s, QJsonObject{{u"title"_s, u"Changed while away"_s}}}});
        QVERIFY(waitFor([&] { return streamTotal() > streams && sp.count() >= 1; }));
        QCOMPARE(sp.last().at(1).toString(), u"Changed while away"_s);
        sp.clear();
        control({{u"act"_s, u"update"_s}, {u"task_id"_s, id}, {u"actor"_s, u"taos-dev"_s}, {u"silent"_s, true},
                 {u"patch"_s, QJsonObject{{u"body"_s, u"New body"_s}}}});
        control({{u"event"_s, QJsonObject{{u"kind"_s, u"task.updated"_s}, {u"payload"_s, QJsonObject{{u"id"_s, id}}}}}}); // no patch: refetch
        QVERIFY(waitFor([&] {
            for (const QList<QVariant> &a : sp)
                if (a.at(2).toString() == u"New body"_s) return true;
            return false;
        }));
    }
    void cached_board_is_read_only_until_the_first_live_fetch_lands()
    {
        {
            BoardEngine warm;
            warm.setRunning(true);
            QVERIFY(waitFor([&] { return loaded(warm); }));
            QVERIFY(waitFor([&] { return QFileInfo::exists(BoardCache::directory() + u"/_last.json"_s); }));
        }
        control({{u"delay_ms"_s, 1500}});
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.readyCount() == 257; }));
        QVERIFY(e.loading());
        QVERIFY(!e.actionsEnabled()); // cached cards are readable, not yet actionable
        control({{u"delay_ms"_s, 0}});
        QVERIFY(waitFor([&] { return !e.loading() && e.actionsEnabled(); }, 15000));
    }

    void hide_finished_is_remembered_per_project()
    {
        forgetHide();
        {
            BoardEngine e;
            QVERIFY(openBoard(e));
            QCOMPARE(e.selectedProjectId(), u"prj-taos"_s);
            QVERIFY(!e.hideFinished());
            e.toggleHideFinished();
            QVERIFY(e.hideFinished());
            settled();
            // the other project has its own choice: off
            e.selectProject(u"prj-site"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-site"_s && loaded(e); }));
            QVERIFY(!e.hideFinished());
            // back to the first: its own choice, on
            e.selectProject(u"prj-taos"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-taos"_s && loaded(e); }));
            QVERIFY(e.hideFinished());
            // Clear switches it off and saves "off"
            e.selectProject(u"prj-site"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-site"_s && loaded(e); }));
            e.toggleHideFinished();
            QVERIFY(e.hideFinished());
            e.clearFilters();
            QVERIFY(!e.hideFinished());
            e.selectProject(u"prj-taos"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-taos"_s && loaded(e); }));
        }
        // a new start: each project opens with its own saved choice
        {
            BoardEngine e;
            QVERIFY(openBoard(e));
            QVERIFY2(e.hideFinished(), "prj-taos was left with Hide finished on, and opened without it");
            e.selectProject(u"prj-site"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-site"_s && loaded(e); }));
            QVERIFY2(!e.hideFinished(), "prj-site was cleared, and opened with Hide finished on");
        }
        forgetHide();
    }

    void hide_finished_keeps_the_done_count()
    {
        forgetHide();
        BoardEngine e;
        QVERIFY(openBoard(e));
        const int done = e.doneCount(), shown = e.doneShown(), ready = e.readyCount();
        QVERIFY(done > 0);
        e.setHideFinished(true);
        QVERIFY(waitFor([&] { return e.hideFinished(); }));
        settled();
        QVERIFY2(e.doneCount() == done, qPrintable(u"doneCount %1 with Hide finished on, %2 without"_s.arg(e.doneCount()).arg(done)));
        QCOMPARE(e.doneShown(), shown);
        QCOMPARE(e.readyCount(), ready);
        QCOMPARE(e.activeFilterCount(), 1);
        // the other filters still narrow the board, Done included, as they do without the switch
        e.toggleLabel(u"ui"_s);
        settled();
        const int doneLabelled = e.doneCount(), readyLabelled = e.readyCount();
        QVERIFY(readyLabelled < ready);
        e.setHideFinished(false);
        settled();
        QCOMPARE(e.doneCount(), doneLabelled);
        QCOMPARE(e.readyCount(), readyLabelled);
        e.setHideFinished(true);
        e.clearFilters();
        settled();
        QCOMPARE(e.doneCount(), done);
        QVERIFY(!e.hideFinished());
        forgetHide();
    }

    void the_flag_is_not_saved()
    {
        forgetHide();
        {
            BoardEngine e;
            e.applyArguments({u"--hide-finished"_s});
            QVERIFY(openBoard(e));
            QVERIFY(e.hideFinished());
            QVERIFY2(savedHide(u"prj-taos"_s) != u"true"_s, "the launch flag was saved");
        }
        {
            BoardEngine e;
            QVERIFY(openBoard(e));
            QVERIFY2(!e.hideFinished(), "--hide-finished came back on the next start");
            // a choice made by the person afterwards is saved as usual
            e.toggleHideFinished();
            QVERIFY(e.hideFinished());
        }
        {
            BoardEngine e;
            QVERIFY(openBoard(e));
            QVERIFY(e.hideFinished());
        }
        forgetHide();
    }

    void hide_finished_settings_missing_or_broken_and_no_done_column()
    {
        forgetHide();
        {
            BoardEngine e;   // no settings file: off
            QVERIFY(openBoard(e));
            QVERIFY(!e.hideFinished());
        }
        {
            QFile f(hideFile());
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(QByteArray("[hide\nprj-taos\x00\xff=???\n=\n[[", 26));
            f.close();
            BoardEngine e;   // a broken settings file: off, and no crash
            QVERIFY(openBoard(e));
            QVERIFY(!e.hideFinished());
            e.toggleHideFinished();
            QVERIFY(e.hideFinished());
        }
        forgetHide();
        {
            // an empty project has no Done column to hide
            BoardEngine e;
            QVERIFY(openBoard(e));
            e.selectProject(u"prj-empty"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-empty"_s && !e.loading(); }));
            QCOMPARE(e.doneCount(), 0);
            e.toggleHideFinished();
            settled();
            QVERIFY(e.hideFinished());
            QCOMPARE(e.doneCount(), 0);
            QCOMPARE(e.firstCardId(), QString());
            e.toggleHideFinished();
            e.selectProject(u"prj-site"_s);
            QVERIFY(waitFor([&] { return e.selectedProjectId() == u"prj-site"_s && loaded(e); }));
            QVERIFY(!e.hideFinished());   // the empty project's choice stays its own
        }
        forgetHide();
    }

    void a_finished_card_opened_on_purpose_stays_open()
    {
        forgetHide();
        BoardEngine e;
        QVERIFY(openBoard(e));
        e.setHideFinished(true);
        settled();
        auto *d = e.doneModelPtr();
        QVERIFY(d->count() > 0);
        const QString done = d->idAt(0);
        QCOMPARE(d->data(d->index(0), CardModel::StatusRole).toString(), u"closed"_s);
        // opened on purpose (search, the palette): it is hidden in the views, but the detail was asked for
        e.selectCard(done);
        QCOMPARE(e.selectedCardId(), done);
        settled();
        QCOMPARE(e.selectedCardId(), done);
        // a live event rebuilds the board: the detail must not jump to another card
        elsewhere(firstId(e.readyModelPtr()), {{u"title"_s, u"changed elsewhere"_s}}, false);
        QVERIFY(waitFor([&] { return titleOf(e, firstId(e.readyModelPtr())) == u"changed elsewhere"_s; }));
        settled();
        QVERIFY2(e.selectedCardId() == done, qPrintable(u"the finished card opened on purpose was left: selection is now %1"_s.arg(e.selectedCardId())));
        // a refresh rebuilds it too
        e.refresh();
        QTest::qWait(800);
        QVERIFY2(e.selectedCardId() == done, qPrintable(u"after a refresh the selection is %1"_s.arg(e.selectedCardId())));
        forgetHide();
    }

    void a_finished_card_opened_by_the_card_flag_stays_open()
    {
        forgetHide();
        QString done;
        {
            BoardEngine e;
            QVERIFY(openBoard(e));
            done = e.doneModelPtr()->idAt(0);
        }
        BoardEngine e;
        e.applyArguments({u"--hide-finished"_s, u"--card"_s, done});
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.state() == u"ready"_s && !e.loading() && e.live(); }));
        QVERIFY(e.hideFinished());
        QTest::qWait(300);
        QVERIFY(waitFor([&] { return e.selectedCardId() == done; }));
        elsewhere(firstId(e.readyModelPtr()), {{u"title"_s, u"changed elsewhere"_s}}, false);
        QTest::qWait(800);
        QVERIFY2(e.selectedCardId() == done, qPrintable(u"--card %1 was left: selection is now %2"_s.arg(done, e.selectedCardId())));
        forgetHide();
    }

    void zz_signed_out_discards_the_cache_and_never_shows_a_form()
    {
        BoardEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return loaded(e); }));
        QVERIFY(waitFor([&] { return QDir(BoardCache::directory()).entryList({u"*.json"_s}).size() >= 1; }));
        m_fake->config({{u"expire"_s, true}}); // the session is gone: the next call is a 401
        e.refresh();
        QVERIFY(waitFor([&] { return e.state() == u"signedout"_s; }));
        QCOMPARE(QDir(BoardCache::directory()).entryList({u"*.json"_s}).size(), 0);
        QCOMPARE(e.totalCount(), 0);
    }
};

QTEST_MAIN(TstProjectsEngine)
#include "tst_projects_engine.moc"

// SPDX-License-Identifier: AGPL-3.0-or-later
// The pure logic of the Projects board: columns, order, lanes, filters, the move table, events, refusals.
#include <QJsonArray>
#include <QJsonDocument>
#include <QtTest>

#include "boardlogic.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp;

namespace {
Card mk(const QString &id, const QString &status, int prio = 0, double created = 1000, const QString &holder = {})
{
    Card c;
    c.id = id;
    c.projectId = u"prj-1"_s;
    c.title = u"Card "_s + id;
    c.status = status;
    c.priority = prio;
    c.createdAt = created;
    c.updatedAt = created;
    if (status == u"claimed"_s)
        c.claimedBy = holder.isEmpty() ? u"alpha"_s : holder;
    return c;
}
QJsonObject ev(const QString &kind, const QJsonObject &payload)
{
    return {{u"kind"_s, kind}, {u"payload"_s, payload}, {u"ts"_s, 1764000000.0}};
}
} // namespace

class TstProjectsLogic : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void status_to_column()
    {
        QCOMPARE(columnOf(u"open"_s), Column::Ready);
        QCOMPARE(columnOf(u"claimed"_s), Column::InProgress);
        QCOMPARE(columnOf(u"closed"_s), Column::Done);
        QCOMPARE(columnOf(u"quarantined"_s), Column::Tray);
        QCOMPARE(columnOf(u"parked"_s), Column::Tray);
        QCOMPARE(columnOf(u"cancelled"_s), Column::None);
        QCOMPARE(columnOf(u"frobnicated"_s), Column::None); // an unknown status is not shown as something it is not
    }
    void order_in_columns()
    {
        QList<Card> r{mk(u"a"_s, u"open"_s, 0, 100), mk(u"b"_s, u"open"_s, 2, 300), mk(u"c"_s, u"open"_s, 2, 200)};
        sortCards(r, Column::Ready);
        QCOMPARE(r[0].id, u"c"_s); // priority first, then the oldest
        QCOMPARE(r[1].id, u"b"_s);
        QCOMPARE(r[2].id, u"a"_s);
        QList<Card> d{mk(u"x"_s, u"closed"_s), mk(u"y"_s, u"closed"_s)};
        d[0].closedAt = 10;
        d[1].closedAt = 20;
        sortCards(d, Column::Done);
        QCOMPARE(d[0].id, u"y"_s); // newest first
    }
    void card_json_roundtrip_and_times()
    {
        const QJsonObject o = QJsonDocument::fromJson(
            R"({"id":"tsk-a","project_id":"p","title":"T","status":"claimed","priority":2,"labels":["ui"],
               "claimed_by":"alpha","claimed_at":"2026-12-01T10:00:00Z","created_at":1760000000.5,"strike_count":2,
               "latest_strike":{"step":"dispatch_failed"}})").object();
        const Card c = Card::fromJson(o);
        QCOMPARE(c.claimedBy, u"alpha"_s);
        QCOMPARE(c.createdAt, 1760000000.5);
        QVERIFY(c.claimedAt > 1.78e9); // ISO string understood
        QCOMPARE(c.strikes, 2);
        QCOMPARE(c.strikeStep, u"dispatch_failed"_s);
        QCOMPARE(c.labels, QStringList{u"ui"_s});
    }
    void filters_and_search()
    {
        Card a = mk(u"tsk-aa1111"_s, u"open"_s);
        a.title = u"Wire the Sidebar"_s;
        a.labels = {u"ui"_s};
        a.assignee = u"alpha"_s;
        a.priority = 2;
        Filters f;
        QVERIFY(matches(a, f));
        f.search = u"sidebar wire"_s; // every word, any order, any case
        QVERIFY(matches(a, f));
        f.search = u"sidebar zzz"_s;
        QVERIFY(!matches(a, f));
        f.search = u"aa1111"_s; // by id
        QVERIFY(matches(a, f));
        f = {};
        f.assignees = {u"beta"_s};
        QVERIFY(!matches(a, f));
        f.assignees = {u"alpha"_s, u"beta"_s};
        QVERIFY(matches(a, f));
        f = {};
        f.labels = {u"docs"_s};
        QVERIFY(!matches(a, f));
        f.labels = {u"ui"_s};
        f.priorities = {2};
        QVERIFY(matches(a, f));
        f.priorities = {1};
        QVERIFY(!matches(a, f));
        QCOMPARE(f.activeCount(), 2);
    }
    void grouping_into_lanes()
    {
        Card a = mk(u"a"_s, u"claimed"_s, 3, 1000, u"alpha"_s);
        Card b = mk(u"b"_s, u"open"_s);
        b.parentId = u"a"_s;
        b.labels = {u"ui"_s, u"docs"_s};
        QCOMPARE(laneOf(a, GroupBy::Assignee).key, u"alpha"_s);
        QCOMPARE(laneOf(b, GroupBy::Assignee).key, QString());
        QCOMPARE(laneOf(b, GroupBy::Assignee).title, u"Unassigned"_s);
        QCOMPARE(laneOf(b, GroupBy::Parent).key, u"a"_s);
        QCOMPARE(laneOf(a, GroupBy::Parent).title, u"No parent"_s);
        QCOMPARE(laneOf(b, GroupBy::Label).key, u"docs"_s); // the first label, alphabetically
        QCOMPARE(laneOf(a, GroupBy::Label).title, u"No label"_s);
        QCOMPARE(laneOf(a, GroupBy::Priority).key, u"3"_s);
        QCOMPARE(laneOf(a, GroupBy::Priority).title, u"Urgent"_s);
    }
    void moveTable_reopenAllowed()
    {
        const Card done = mk(u"d"_s, u"closed"_s);
        const MoveResult m = moveTable(done, Column::Ready, u"usr_1"_s);
        QVERIFY(m.allowed);
        QCOMPARE(m.ops.size(), 1);
        QCOMPARE(int(m.ops[0].kind), int(Op::Reopen));
        const MoveResult back = moveTable(done, Column::InProgress, u"usr_1"_s); // reopen, then take it
        QVERIFY(back.allowed);
        QCOMPARE(back.ops.size(), 2);
        QCOMPARE(int(back.ops[0].kind), int(Op::Reopen));
        QCOMPARE(int(back.ops[1].kind), int(Op::Claim));
        QCOMPARE(back.ops[1].actor, u"usr_1"_s);
    }
    void moveTable_everyPair()
    {
        const QString me = u"usr_1"_s;
        auto kinds = [&](const Card &c, Column t) {
            QList<int> k;
            const MoveResult m = moveTable(c, t, me);
            for (const Op &o : m.ops)
                k << int(o.kind);
            return k;
        };
        QCOMPARE(kinds(mk(u"r"_s, u"open"_s), Column::InProgress), (QList<int>{Op::Claim}));
        QCOMPARE(kinds(mk(u"r"_s, u"open"_s), Column::Done), (QList<int>{Op::Close}));
        // the card is handed back as its holder: the controller refuses a release by anyone else
        const MoveResult rel = moveTable(mk(u"p"_s, u"claimed"_s, 0, 1, u"alpha"_s), Column::Ready, me);
        QVERIFY(rel.allowed);
        QCOMPARE(rel.ops[0].actor, u"alpha"_s);
        QCOMPARE(int(rel.ops[0].kind), int(Op::Release));
        QCOMPARE(kinds(mk(u"p"_s, u"claimed"_s), Column::Done), (QList<int>{Op::Close}));
        // same column: nothing to do, and no refusal text
        const MoveResult same = moveTable(mk(u"r"_s, u"open"_s), Column::Ready, me);
        QVERIFY(!same.allowed);
        QVERIFY(same.refusal.isEmpty());
        // refusals
        const MoveResult q = moveTable(mk(u"q"_s, u"quarantined"_s), Column::InProgress, me);
        QVERIFY(!q.allowed);
        QVERIFY(q.refusal.contains(u"quarantine"_s));
        QCOMPARE(kinds(mk(u"q"_s, u"quarantined"_s), Column::Ready), (QList<int>{Op::Unquarantine}));
        QVERIFY(!moveTable(mk(u"k"_s, u"parked"_s), Column::Ready, me).allowed);
        QVERIFY(!moveTable(mk(u"x"_s, u"cancelled"_s), Column::Ready, me).allowed);
        QVERIFY(!moveTable(mk(u"r"_s, u"open"_s), Column::Tray, me).allowed);
        Card busy = mk(u"b"_s, u"open"_s);
        busy.pending = true;
        QVERIFY(!moveTable(busy, Column::InProgress, me).allowed); // one action at a time per card
    }
    void moveOptions_list_matches_table()
    {
        const QList<MoveOption> o = moveOptions(mk(u"r"_s, u"open"_s), u"usr_1"_s);
        QStringList ids;
        for (const MoveOption &m : o)
            if (m.enabled)
                ids << m.id;
        QCOMPARE(ids, (QStringList{u"inprogress"_s, u"done"_s}));
    }
    void optimistic_state()
    {
        Card c = mk(u"r"_s, u"open"_s);
        applyOptimistic(c, Op::Claim, u"usr_1"_s, 2000);
        QCOMPARE(c.status, u"claimed"_s);
        QCOMPARE(c.claimedBy, u"usr_1"_s);
        applyOptimistic(c, Op::Close, u"usr_1"_s, 2100);
        QCOMPARE(c.status, u"closed"_s);
        QCOMPARE(c.closedAt, 2100.0);
        applyOptimistic(c, Op::Reopen, u"usr_1"_s, 2200);
        QCOMPARE(c.status, u"open"_s);
        QVERIFY(c.claimedBy.isEmpty());
    }
    void eventApply_taskClaimedMovesCard()
    {
        QHash<QString, Card> cards{{u"a"_s, mk(u"a"_s, u"open"_s)}};
        const EventEffect fx = applyEvent(cards, ev(u"task.claimed"_s, {{u"id"_s, u"a"_s}, {u"claimed_by"_s, u"beta"_s}}), {});
        QCOMPARE(cards[u"a"_s].status, u"claimed"_s);
        QCOMPARE(cards[u"a"_s].claimedBy, u"beta"_s);
        QCOMPARE(fx.changed, QStringList{u"a"_s});
        QVERIFY(fx.refetch.isEmpty());
        QVERIFY(!fx.refetchAll);
        // applying the same event again changes nothing more (the echo of the person's own claim)
        applyEvent(cards, ev(u"task.claimed"_s, {{u"id"_s, u"a"_s}, {u"claimed_by"_s, u"beta"_s}}), {});
        QCOMPARE(cards[u"a"_s].claimedBy, u"beta"_s);
    }
    void eventApply_everyKind()
    {
        QHash<QString, Card> cards{{u"a"_s, mk(u"a"_s, u"claimed"_s)}, {u"c"_s, mk(u"c"_s, u"closed"_s)}};
        applyEvent(cards, ev(u"task.released"_s, {{u"id"_s, u"a"_s}}), {});
        QCOMPARE(cards[u"a"_s].status, u"open"_s);
        QVERIFY(cards[u"a"_s].claimedBy.isEmpty());
        applyEvent(cards, ev(u"task.closed"_s, {{u"id"_s, u"a"_s}, {u"closed_by"_s, u"beta"_s}}), {});
        QCOMPARE(cards[u"a"_s].status, u"closed"_s);
        QCOMPARE(cards[u"a"_s].closedBy, u"beta"_s);
        applyEvent(cards, ev(u"task.reopened"_s, {{u"id"_s, u"c"_s}}), {});
        QCOMPARE(cards[u"c"_s].status, u"open"_s);
        applyEvent(cards, ev(u"task.updated"_s, {{u"id"_s, u"c"_s}, {u"patch"_s, QJsonObject{{u"title"_s, u"New"_s}, {u"priority"_s, 3}, {u"labels"_s, QJsonArray{u"x"_s}}}}}), {});
        QCOMPARE(cards[u"c"_s].title, u"New"_s);
        QCOMPARE(cards[u"c"_s].priority, 3);
        QCOMPARE(cards[u"c"_s].labels, QStringList{u"x"_s});
        applyEvent(cards, ev(u"task.quarantined"_s, {{u"id"_s, u"c"_s}, {u"strike_count"_s, 3}}), {});
        QCOMPARE(cards[u"c"_s].status, u"quarantined"_s);
        QCOMPARE(cards[u"c"_s].strikes, 3);
        applyEvent(cards, ev(u"task.unquarantined"_s, {{u"id"_s, u"c"_s}}), {});
        QCOMPARE(cards[u"c"_s].status, u"open"_s);
        QCOMPARE(cards[u"c"_s].strikes, 0);
        applyEvent(cards, ev(u"task.parked"_s, {{u"id"_s, u"c"_s}}), {});
        QCOMPARE(cards[u"c"_s].status, u"parked"_s);
    }
    void eventApply_createdAndDetail()
    {
        QHash<QString, Card> cards;
        const QJsonObject t{{u"id"_s, u"n"_s}, {u"project_id"_s, u"prj-1"_s}, {u"title"_s, u"Fresh"_s}, {u"status"_s, u"open"_s}};
        const EventEffect fx = applyEvent(cards, ev(u"task.created"_s, {{u"id"_s, u"n"_s}, {u"task"_s, t}}), {});
        QCOMPARE(fx.added, QStringList{u"n"_s});
        QVERIFY(cards[u"n"_s].isNew);
        const EventEffect cm = applyEvent(cards, ev(u"comment.added"_s, {{u"task_id"_s, u"n"_s}, {u"comment"_s, QJsonObject{}}}), {});
        QVERIFY(cm.detailChanged);
        QCOMPARE(cm.detailId, u"n"_s);
        QCOMPARE(cards[u"n"_s].comments, 1);
        const EventEffect ck = applyEvent(cards, ev(u"checklist.item.created"_s, {{u"id"_s, u"i"_s}, {u"task_id"_s, u"n"_s}}), {});
        QVERIFY(ck.detailChanged);
    }
    void eventApply_unknownKindRefetches()
    {
        QHash<QString, Card> cards{{u"a"_s, mk(u"a"_s, u"open"_s)}};
        const EventEffect fx = applyEvent(cards, ev(u"task.teleported"_s, {{u"id"_s, u"a"_s}}), {});
        QCOMPARE(fx.refetch, QStringList{u"a"_s});
        const EventEffect none = applyEvent(cards, ev(u"project.renamed"_s, {}), {});
        QVERIFY(none.refetchAll);
        // an event for a card we do not hold: refetch it rather than guess
        const EventEffect miss = applyEvent(cards, ev(u"task.claimed"_s, {{u"id"_s, u"zz"_s}, {u"claimed_by"_s, u"b"_s}}), {});
        QCOMPARE(miss.refetch, QStringList{u"zz"_s});
        QVERIFY(!cards.contains(u"zz"_s));
    }
    void eventApply_leavesPendingCardsAlone()
    {
        QHash<QString, Card> cards{{u"a"_s, mk(u"a"_s, u"open"_s)}};
        cards[u"a"_s].pending = true;
        const EventEffect fx = applyEvent(cards, ev(u"task.claimed"_s, {{u"id"_s, u"a"_s}, {u"claimed_by"_s, u"beta"_s}}), {u"a"_s});
        QCOMPARE(cards[u"a"_s].status, u"open"_s);
        QVERIFY(fx.changed.isEmpty());
    }
    void refusals_in_plain_words()
    {
        QCOMPARE(refusalText(409, u"already claimed"_s, u"Strata-dev"_s), u"Already held by Strata-dev."_s);
        QVERIFY(refusalText(409, u"agent already holds an active task"_s).contains(u"already"_s));
        QCOMPARE(refusalText(409, u"task is not closed"_s), u"It is not closed any more, so there is nothing to reopen."_s);
        QVERIFY(refusalText(403, u""_s).contains(u"allowed"_s));
        QVERIFY(refusalText(404, u""_s).contains(u"gone"_s));
        QCOMPARE(refusalText(422, u"title must not be empty"_s), u"title must not be empty"_s); // the controller's own words
    }
    void age_text()
    {
        const qint64 now = 1764000000000;
        QCOMPARE(ageText(1764000000 - 20, now), u"now"_s);
        QCOMPARE(ageText(1764000000 - 300, now), u"5m"_s);
        QCOMPARE(ageText(1764000000 - 3 * 3600, now), u"3h"_s);
        QCOMPARE(ageText(1764000000 - 2 * 86400, now), u"2d"_s);
        QCOMPARE(ageText(1764000000 - 45 * 86400, now), u"6w"_s);
        QCOMPARE(ageText(0, now), QString()); // unknown is not "now"
    }
    void hide_finished_drops_done_cards()
    {
        Card a = mk(u"a"_s, u"open"_s);
        Card b = mk(u"b"_s, u"claimed"_s);
        Card c = mk(u"c"_s, u"closed"_s);
        Filters f;
        QVERIFY(matches(a, f));
        QVERIFY(matches(b, f));
        QVERIFY(matches(c, f));
        f.hideFinished = true;
        QVERIFY(matches(a, f));
        QVERIFY(matches(b, f));
        QVERIFY(!matches(c, f)); // closed cards are hidden
        QCOMPARE(f.activeCount(), 1);
        f = {};
        f.search = u"something"_s;
        f.hideFinished = true;
        QCOMPARE(f.activeCount(), 2);
    }
};

QTEST_APPLESS_MAIN(TstProjectsLogic)
#include "tst_projects_logic.moc"

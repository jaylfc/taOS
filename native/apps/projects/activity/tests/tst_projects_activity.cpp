// SPDX-License-Identifier: AGPL-3.0-or-later
// Projects Activity tab tests: words, unknown kind, grouping, load-more, scroll position
#include <QDateTime>
#include <QTime>
#include <QSet>
#include <QVariantMap>
#include <QtTest>

#include "activityengine.h"
#include "activitywords.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp::Activity;

class TstProjectsActivity : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    // ---- 1: every_known_kind_has_words (table test) ----
    // Every kind the controller logs today has a plain word; unknown kinds fall
    // back to dots turned into spaces.
    void every_known_kind_has_words()
    {
        QSet<QString> expectedKinds;
        expectedKinds << QStringLiteral("project.created")
                      << QStringLiteral("project.updated")
                      << QStringLiteral("project.settings.updated")
                      << QStringLiteral("project.archived")
                      << QStringLiteral("project.deleted")
                      << QStringLiteral("member.added")
                      << QStringLiteral("member.removed")
                      << QStringLiteral("member.grants_revoked")
                      << QStringLiteral("project.lead_changed")
                      << QStringLiteral("task.created")
                      << QStringLiteral("task.claimed")
                      << QStringLiteral("task.claimable")
                      << QStringLiteral("task.closed")
                      << QStringLiteral("task.qmd_index_failed")
                      << QStringLiteral("task.reopened")
                      << QStringLiteral("task.unquarantined")
                      << QStringLiteral("checklist.item.created")
                      << QStringLiteral("element.created")
                      << QStringLiteral("element.updated")
                      << QStringLiteral("element.archived")
                      << QStringLiteral("element.deleted")
                      << QStringLiteral("list.created")
                      << QStringLiteral("list.deleted")
                      << QStringLiteral("list.updated")
                      << QStringLiteral("entry.created")
                      << QStringLiteral("entry.deleted")
                      << QStringLiteral("entry.reordered")
                      << QStringLiteral("entry.updated");

        QCOMPARE(expectedKinds.size(), kindMap().size());
        for (const QString &kind : expectedKinds) {
            QString word = kindToWord(kind);
            QVERIFY2(!word.isEmpty(), "known kind has no word");
            QVERIFY2(!word.contains(QLatin1Char('.')), "kind word still has dots");
            QVERIFY2(!word.contains(QLatin1Char('{')) && !word.contains(QLatin1Char('}')), "kind word looks like raw JSON");
            QVERIFY2(word == word.trimmed(), "kind word has surrounding spaces");
        }
    }

    // ---- 2: an_unknown_kind_or_person_is_plain ----
    void an_unknown_kind_or_person_is_plain()
    {
        QCOMPARE(kindToWord(QStringLiteral("some.random.kind")), QStringLiteral("some random kind"));
        QCOMPARE(kindToWord(QStringLiteral("org.event")), QStringLiteral("org event"));
        QCOMPARE(kindToWord(QStringLiteral("a..b")), QStringLiteral("a b"));   // multiple dots collapse
        QCOMPARE(kindToWord(QStringLiteral("leading.trailing.")), QStringLiteral("leading trailing")); // trimmed
    }

    static QVariantMap makeItem(const QString &id, const QString &actor, const QString &kind, qint64 createdAt)
    {
        QVariantMap payload;
        if (kind == QLatin1String("task.closed") || kind == QLatin1String("task.created")
            || kind == QLatin1String("task.claimed") || kind == QLatin1String("checklist.item.created"))
            payload[QStringLiteral("task_id")] = id;
        QVariantMap item;
        item[QStringLiteral("id")] = id;
        item[QStringLiteral("actor_id")] = actor;
        item[QStringLiteral("kind")] = kind;
        item[QStringLiteral("payload")] = payload;
        item[QStringLiteral("created_at")] = (double)createdAt;
        return item;
    }

    // ---- 3: rows_are_grouped_by_day ----
    void rows_are_grouped_by_day()
    {
        ActivityEngine engine;
        QDateTime now = QDateTime::currentDateTime();
        QDateTime todayStart = QDateTime(now.date(), QTime(0, 0));
        QDateTime yesterdayStart = todayStart.addDays(-1);

        QVariantList items;
        items << makeItem(QStringLiteral("t-1"), QStringLiteral("actor-1"), QStringLiteral("task.closed"),
                          yesterdayStart.addSecs(3600).toSecsSinceEpoch());
        items << makeItem(QStringLiteral("t-2"), QStringLiteral("actor-2"), QStringLiteral("task.created"),
                          yesterdayStart.addSecs(7200).toSecsSinceEpoch());
        items << makeItem(QStringLiteral("c-1"), QStringLiteral("actor-3"), QStringLiteral("task.claimed"),
                          todayStart.addSecs(1800).toSecsSinceEpoch());

        QVariantMap reply;
        reply[QStringLiteral("items")] = items;
        engine.onReply(reply);

        QVariantList rows = engine.rows();
        // Two day separators plus three entries: newest day (today) first.
        QCOMPARE(rows.size(), 5);
        QCOMPARE(rows.at(0).toMap().value(QStringLiteral("day")).toString(), todayStart.toString(QStringLiteral("MMM d")));
        QCOMPARE(rows.at(1).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task claimed"));
        QCOMPARE(rows.at(2).toMap().value(QStringLiteral("day")).toString(), yesterdayStart.toString(QStringLiteral("MMM d")));
        QCOMPARE(rows.at(3).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task closed"));
        QCOMPARE(rows.at(4).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task created"));
    }

    // ---- 4: load_more_stops_at_500 ----
    void load_more_stops_at_500()
    {
        ActivityEngine engine; // no project, no client: fetch() no-ops but the limit still steps
        QCOMPARE(engine.limit(), 20);
        engine.loadMore();
        QCOMPARE(engine.limit(), 50);
        engine.loadMore();
        QCOMPARE(engine.limit(), 100);
        engine.loadMore();
        QCOMPARE(engine.limit(), 250);
        engine.loadMore();
        QCOMPARE(engine.limit(), 500);
        engine.loadMore();
        QCOMPARE(engine.limit(), 500); // 500 reached: stops
    }

    // ---- 5: a_refetch_keeps_the_scroll_position ----
    void a_refetch_keeps_the_scroll_position()
    {
        ActivityEngine engine;
        QDateTime todayStart = QDateTime(QDateTime::currentDateTime().date(), QTime(0, 0));
        QVariantList items;
        items << makeItem(QStringLiteral("t-1"), QStringLiteral("actor-1"), QStringLiteral("task.closed"),
                          todayStart.addSecs(3600).toSecsSinceEpoch());
        QVariantMap reply;
        reply[QStringLiteral("items")] = items;
        engine.onReply(reply);
        QVariantList first = engine.rows();

        engine.onReply(reply); // refetch with identical data: new events, same shape
        QVariantList second = engine.rows();

        QCOMPARE(first, second); // stable grouped structure: ListView can keep the scroll position
    }
};

QTEST_MAIN(TstProjectsActivity)
#include "tst_projects_activity.moc"

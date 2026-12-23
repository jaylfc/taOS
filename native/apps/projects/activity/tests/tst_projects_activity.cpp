// SPDX-License-Identifier: AGPL-3.0-or-later
// Projects Activity tab tests: words, unknown kind, grouping, load-more, scroll position
#include <QDateTime>
#include <QEventLoop>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QSet>
#include <QSignalSpy>
#include <QVariantMap>
#include <QtTest>

#include "activityengine.h"
#include "activitywords.h"

namespace {
// The QML ListView's C++ class is QQuickListView; find it without needing that
// header (not shipped as a public include in this Qt).
QQuickItem *findListView(QObject *root)
{
    if (!root)
        return nullptr;
    QQuickItem *item = qobject_cast<QQuickItem *>(root);
    if (item && QString::fromLatin1(item->metaObject()->className()) == QStringLiteral("QQuickListView"))
        return item;
    for (QObject *child : root->children())
        if (QQuickItem *found = findListView(child))
            return found;
    return nullptr;
}
} // namespace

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
    // Newest day first; newest event within a day first, even when the input
    // list is not already in newest-first order.
    void rows_are_grouped_by_day()
    {
        ActivityEngine engine;
        QDateTime now = QDateTime::currentDateTime();
        QDateTime todayStart = QDateTime(now.date(), QTime(0, 0));
        QDateTime yesterdayStart = todayStart.addDays(-1);

        // Input is deliberately not newest-first within either day.
        QVariantList items;
        items << makeItem(QStringLiteral("t-1"), QStringLiteral("actor-1"), QStringLiteral("task.closed"),
                          yesterdayStart.addSecs(3600).toSecsSinceEpoch());   // yesterday 01:00
        items << makeItem(QStringLiteral("t-2"), QStringLiteral("actor-2"), QStringLiteral("task.created"),
                          yesterdayStart.addSecs(7200).toSecsSinceEpoch());   // yesterday 02:00 (newer)
        items << makeItem(QStringLiteral("c-1"), QStringLiteral("actor-3"), QStringLiteral("task.claimed"),
                          todayStart.addSecs(1800).toSecsSinceEpoch());       // today 00:30
        items << makeItem(QStringLiteral("c-2"), QStringLiteral("actor-4"), QStringLiteral("task.closed"),
                          todayStart.addSecs(5400).toSecsSinceEpoch());       // today 01:30 (newest)

        QVariantMap reply;
        reply[QStringLiteral("items")] = items;
        engine.onReply(reply);

        QVariantList rows = engine.rows();
        // Two day separators plus four entries: newest day (today) first, newest
        // event within each day first.
        QCOMPARE(rows.size(), 6);
        QCOMPARE(rows.at(0).toMap().value(QStringLiteral("day")).toString(), todayStart.toString(QStringLiteral("MMM d")));
        QCOMPARE(rows.at(1).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task closed"));  // today 01:30
        QCOMPARE(rows.at(2).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task claimed")); // today 00:30
        QCOMPARE(rows.at(3).toMap().value(QStringLiteral("day")).toString(), yesterdayStart.toString(QStringLiteral("MMM d")));
        QCOMPARE(rows.at(4).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task created")); // yesterday 02:00
        QCOMPARE(rows.at(5).toMap().value(QStringLiteral("kindWord")).toString(), QStringLiteral("Task closed"));  // yesterday 01:00
    }

    // ---- 4: load_more_stops_at_500 ----
    // A project is set so fetch() is attempted (no client: the refused/error path
    // is observable through loadingChanged). Each loadMore() must invoke fetch()
    // and step the limit, stopping at 500 (where it says no more is available).
    void load_more_stops_at_500()
    {
        ActivityEngine engine;
        engine.setActive(true);
        engine.setProjectId(QStringLiteral("prj-1")); // fetch attempted; no client -> refused/error path
        QSignalSpy loading(&engine, &ActivityEngine::loadingChanged);

        QCOMPARE(engine.limit(), 20);
        engine.loadMore();
        QCOMPARE(engine.limit(), 50);
        engine.loadMore();
        QCOMPARE(engine.limit(), 100);
        engine.loadMore();
        QCOMPARE(engine.limit(), 250);
        engine.loadMore();
        QCOMPARE(engine.limit(), 500);
        const int fetches = loading.count(); // each loadMore that changed the limit ran fetch (loading true+false)
        QCOMPARE(fetches, 8); // 4 limit-changing loadMores x 2 loading transitions

        engine.loadMore(); // 500 reached: nothing more to say, no further request
        QCOMPARE(engine.limit(), 500); // stops at the cap
        QCOMPARE(loading.count(), fetches); // no additional fetch once capped
        QCOMPARE(engine.maxLimit(), 500);
        QCOMPARE(engine.rows().size(), 0); // no client: no rows grow
    }

    // ---- 5: a_refetch_keeps_the_scroll_position ----
    // Loads the real ActivityTab QML, scrolls the list, drives a refetch through
    // the engine's loading transitions and verifies ListView.contentY is
    // restored. Deleting the loadingChanged restore logic makes this fail.
    void a_refetch_keeps_the_scroll_position()
    {
        // Minimal theme singletons so ActivityTab.qml (which imports Taos.Style via
        // Look) loads without the real theme manager; the scroll test only needs
        // the tokens to exist.
        QObject styleMock;
        for (const char *name : {"dark", "ground", "text", "textSecondary", "textTertiary", "accent",
                                 "danger", "warning", "ok", "live", "selection", "focusRing", "scrollbar",
                                 "surface", "raised", "series1", "series2", "hairline", "glassTint",
                                 "glassStroke", "accentText", "scrim"})
            styleMock.setProperty(name, QStringLiteral("#000000"));
        styleMock.setProperty("compactWidth", 400);
        styleMock.setProperty("minHit", 44);
        styleMock.setProperty("reduceMotion", true);
        QObject taosMock;
        taosMock.setProperty("style", QVariant::fromValue(&styleMock));
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &taosMock);
        qmlRegisterSingletonInstance("Taos.Style", 1, 0, "TaosStyle", &styleMock);

        QQmlEngine qml;
        qml.addImportPath(QStringLiteral(TAOS_APPS_QML_DIR));
        QQmlComponent component(&qml, QUrl(QStringLiteral("qrc:/my.taos.projects/activity/ActivityTab.qml")));
        if (component.status() == QQmlComponent::Loading) {
            QEventLoop loop;
            QObject::connect(&component, &QQmlComponent::statusChanged, &loop, &QEventLoop::quit,
                             Qt::QueuedConnection);
            loop.exec(QEventLoop::ExcludeUserInputEvents);
        }
        QVERIFY2(component.isReady(), qPrintable(component.errorString()));

        QObject *context = new QObject;
        context->setProperty("projectId", QStringLiteral("prj-1"));
        QObject *board = new QObject;
        QVariantMap initial;
        initial[QStringLiteral("context")] = QVariant::fromValue(context);
        initial[QStringLiteral("board")] = QVariant::fromValue(board);
        initial[QStringLiteral("narrow")] = false;
        initial[QStringLiteral("mid")] = false;
        initial[QStringLiteral("active")] = true;
        initial[QStringLiteral("startupArgs")] = QVariantList();
        QObject *root = component.createWithInitialProperties(initial);
        QVERIFY(root);

        // Let the initial setProjectId fetch (loading true->false, no client)
        // and its scroll-restore callLater flush before we touch the list.
        QCoreApplication::processEvents();
        QTest::qWait(30);

        ActivityEngine *engine = nullptr;
        for (QObject *child : root->children()) {
            engine = qobject_cast<ActivityEngine *>(child);
            if (engine)
                break;
        }
        QVERIFY(engine);

        QQuickItem *list = findListView(root);
        QVERIFY(list);

        QVariantList items;
        const qint64 base = QDateTime::currentDateTime().toSecsSinceEpoch();
        items << makeItem(QStringLiteral("t-1"), QStringLiteral("actor-1"), QStringLiteral("task.closed"), base - 3600);
        items << makeItem(QStringLiteral("t-2"), QStringLiteral("actor-2"), QStringLiteral("task.created"), base - 7200);
        items << makeItem(QStringLiteral("t-3"), QStringLiteral("actor-3"), QStringLiteral("task.claimed"), base - 10800);
        engine->onReply({{QStringLiteral("items"), items}});

        // Let the QML bind the new model and size the list.
        for (int i = 0; i < 50 && list->property("contentHeight").toDouble() < 120; ++i) {
            QCoreApplication::processEvents();
            QTest::qWait(10);
        }
        QVERIFY(list->property("contentHeight").toDouble() >= 120);

        const double saved = 100.0;
        list->setProperty("contentY", saved);
        QCOMPARE(list->property("contentY").toDouble(), saved);

        // Refetch: loading true saves the scroll position, loading false restores it.
        engine->fetch();
        QTest::qWait(20);
        // Nudge the scroll position as if the model reset moved it while fetching.
        list->setProperty("contentY", 50.0);
        QCoreApplication::processEvents();
        QTest::qWait(50);

        QCOMPARE(list->property("contentY").toDouble(), saved);

        delete root;
        delete context;
        delete board;
    }

};

QTEST_MAIN(TstProjectsActivity)
#include "tst_projects_activity.moc"

// SPDX-License-Identifier: AGPL-3.0-or-later
// The Activity tab of the Projects app. The words and the day grouping are checked on the engine alone; the page
// itself runs in the real app against the fake controller (tests/fake_activity.py answers the activity route with
// limit 100 or more): it loads when it becomes active, names come from the members and the agent registry, the
// filters keep what they say, nothing is asked while nothing changes, a refresh keeps the list in place, a card row
// opens its card, and a project change throws an old answer away.
#include <QDir>
#include <QFile>
#include <QKeyEvent>
#include <QSet>
#include <QTemporaryDir>
#include <ctime>

#include "../../tests/shellhelpers.h"
#include "activityengine.h"
#include "activitywords.h"

using namespace Taos::ProjectsApp::Activity;

namespace {
QVariantMap makeItem(const QString &id, const QString &actor, const QString &kind, qint64 createdAt, const QVariantMap &payload = {})
{
    return {{u"id"_s, id}, {u"actor_id"_s, actor}, {u"kind"_s, kind}, {u"payload"_s, payload}, {u"created_at"_s, double(createdAt)}};
}
QVariantList entryRows(const QVariantList &rows)
{
    QVariantList out;
    for (const QVariant &r : rows)
        if (r.toMap().value(u"day"_s).toString().isEmpty())
            out << r;
    return out;
}
// Every text shown inside an item.
QStringList textsIn(QQuickItem *root)
{
    QStringList out;
    for (QQuickItem *i : findItems(root, [](QQuickItem *i) { return i->isVisible() && i->property("text").isValid(); }))
        if (!i->property("text").toString().isEmpty())
            out << i->property("text").toString();
    return out;
}
} // namespace

class TstProjectsActivity : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return jsonOf(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact)));
    }
    QJsonArray activityReqs()
    {
        return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"activity_reqs"_s).toArray();
    }
    static QObject *named(QQuickWindow *w, const QString &n)
    {
        return w->objectName() == n ? w : w->findChild<QObject *>(n, Qt::FindChildrenRecursively);
    }
    static QQuickItem *tab(QQuickWindow *w) { return byName(w, u"activityTab"_s); }
    static QObject *engine(QQuickWindow *w)
    {
        QQuickItem *t = tab(w);
        return t ? t->findChild<QObject *>(u"activityEngine"_s) : nullptr;
    }
    static QVariantList rows(QQuickWindow *w) { return engine(w) ? engine(w)->property("rows").toList() : QVariantList(); }
    static QStringList peopleOf(QQuickWindow *w)
    {
        QStringList out;
        for (const QVariant &r : entryRows(rows(w)))
            out << r.toMap().value(u"person"_s).toString();
        return out;
    }
    // The places of a name in the person filter.
    static QList<int> choicesNamed(QQuickWindow *w, const QString &name)
    {
        QList<int> out;
        const QVariantList choices = engine(w)->property("personModel").toList();
        for (int i = 0; i < choices.size(); ++i)
            if (choices.at(i).toMap().value(u"name"_s).toString() == name)
                out << i;
        return out;
    }
    // How often the members of prj-taos were asked for.
    int memberReqs()
    {
        int n = 0;
        for (const QJsonValue &v : jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"invite_reqs"_s).toArray())
            n += v.toObject().value(u"path"_s).toString() == u"/api/projects/prj-taos/members"_s;
        return n;
    }
    static bool pick(QQuickWindow *w, const QString &id)
    {
        return QMetaObject::invokeMethod(named(w, u"tabRegistry"_s), "pick", Q_ARG(QVariant, id));
    }
    // The shown rows of the list, top to bottom, entries only (a day heading is not a row).
    static QList<QQuickItem *> shownRows(QQuickWindow *w)
    {
        QList<QQuickItem *> out = findItems(tab(w), [](QQuickItem *i) {
            return i->objectName() == u"activityRow"_s && i->isVisible() && i->height() > 0;
        });
        std::sort(out.begin(), out.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene({0, 0}).y() < b->mapToScene({0, 0}).y(); });
        return out;
    }
    static QQuickItem *rowFor(QQuickWindow *w, const QString &kind)
    {
        for (QQuickItem *r : shownRows(w))
            if (r->property("entry").toMap().value(u"kind"_s).toString() == kind)
                return r;
        return nullptr;
    }
    QByteArray diag(QQuickWindow *w)
    {
        QObject *e = engine(w);
        if (!e)
            return "no activity engine";
        return u"project=%1 active=%2 loading=%3 rows=%4 error=%5 reqs=%6"_s.arg(e->property("projectId").toString())
            .arg(e->property("active").toBool()).arg(e->property("loading").toBool()).arg(e->property("rows").toList().size())
            .arg(e->property("errorText").toString()).arg(activityReqs().size()).toUtf8();
    }
    QQuickWindow *open(int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = named(w, u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000))
            return nullptr;
        if (!waitFor([&] { return named(w, u"tabRegistry"_s)->property("ids").toStringList().contains(u"activity"_s); }))
            return nullptr;
        return w;
    }
    QQuickWindow *openActivity(int width = 1280, int height = 820)
    {
        QQuickWindow *w = open(width, height);
        if (!w)
            return nullptr;
        pick(w, u"activity"_s);
        if (!waitFor([&] { return !shownRows(w).isEmpty() && engine(w) && !engine(w)->property("loading").toBool(); }, 10000))
            return nullptr;
        return w;
    }
    // The person picks row "at" of a drop-down, as the keyboard or the list of choices does.
    static void choose(QQuickItem *combo, int at)
    {
        combo->setProperty("currentIndex", at);
        QMetaObject::invokeMethod(combo, "activated", Q_ARG(int, at));
    }
    // Another person changes a card of prj-taos: the board engine hears it on the project's events.
    void changeACard(const QString &card, const QString &title)
    {
        control({{u"act"_s, u"update"_s}, {u"project_id"_s, u"prj-taos"_s}, {u"task_id"_s, card}, {u"actor"_s, u"hognek"_s},
                 {u"patch"_s, QJsonObject{{u"title"_s, title}}}});
    }
    // A GET as the signed-in person, through the app's own client.
    static QJsonValue apiGet(const QString &path, const QJsonObject &query = {})
    {
        QJsonValue out;
        bool done = false;
        QObject ctx;
        Taos::defaultClient()->http(u"GET"_s, path, query)->then(&ctx, [&](const Taos::Result &r) {
            out = r.ok() ? r.value : QJsonValue(u"refused %1"_s.arg(r.error.message()));
            done = true;
        });
        waitFor([&] { return done; });
        return out;
    }
    // The card of the newest seeded entry (task.claimed on the first open card of the board).
    static QString seededCard()
    {
        const QJsonArray items = apiGet(u"/api/projects/prj-taos/activity"_s, {{u"limit"_s, 100}}).toObject().value(u"items"_s).toArray();
        return items.isEmpty() ? QString() : items.first().toObject().value(u"payload"_s).toObject().value(u"task_id"_s).toString();
    }

private Q_SLOTS:
    void initTestCase()
    {
        // the day of an entry is a calendar day in this zone, also when its clocks change
        qputenv("TZ", "Europe/London");
        tzset();
        QVERIFY(m_cache.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = quint16(m_fake->url().port());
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}});
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }

    // ---- the engine alone ---------------------------------------------------------------------

    // Every kind the controller logs today has a plain word.
    void every_known_kind_has_words()
    {
        const QStringList kinds{u"project.created"_s, u"project.updated"_s, u"project.settings.updated"_s, u"project.archived"_s,
                                u"project.deleted"_s, u"member.added"_s, u"member.removed"_s, u"member.grants_revoked"_s,
                                u"project.lead_changed"_s, u"task.created"_s, u"task.claimed"_s, u"task.claimable"_s,
                                u"task.closed"_s, u"task.qmd_index_failed"_s, u"task.reopened"_s, u"task.unquarantined"_s,
                                u"checklist.item.created"_s, u"element.created"_s, u"element.updated"_s, u"element.archived"_s,
                                u"element.deleted"_s, u"list.created"_s, u"list.deleted"_s, u"list.updated"_s,
                                u"entry.created"_s, u"entry.deleted"_s, u"entry.reordered"_s, u"entry.updated"_s};
        QCOMPARE(kinds.size(), kindMap().size());
        for (const QString &kind : kinds) {
            const QString word = kindToWord(kind);
            QVERIFY2(!word.isEmpty() && !word.contains(u'.') && word == word.trimmed(), qPrintable(kind));
        }
    }

    void an_unknown_kind_is_plain()
    {
        QCOMPARE(kindToWord(u"some.random.kind"_s), u"some random kind"_s);
        QCOMPARE(kindToWord(u"a..b"_s), u"a b"_s);
        QCOMPARE(kindToWord(u"leading.trailing."_s), u"leading trailing"_s);
    }

    // Newest day first, newest event first within a day, even when the answer is not in that order.
    void rows_are_grouped_by_day()
    {
        ActivityEngine e;
        const QDateTime today(QDate::currentDate(), QTime(0, 0));
        const QDateTime yesterday = today.addDays(-1);
        e.onReply({{u"items"_s, QVariantList{
            makeItem(u"a1"_s, u"x"_s, u"task.closed"_s, yesterday.addSecs(3600).toSecsSinceEpoch()),
            makeItem(u"a2"_s, u"x"_s, u"task.created"_s, yesterday.addSecs(7200).toSecsSinceEpoch()),
            makeItem(u"a3"_s, u"x"_s, u"task.claimed"_s, today.addSecs(1800).toSecsSinceEpoch()),
            makeItem(u"a4"_s, u"x"_s, u"project.updated"_s, today.addSecs(5400).toSecsSinceEpoch())}}});
        const QVariantList r = e.rows();
        QCOMPARE(r.size(), 6);
        QVERIFY(!r.at(0).toMap().value(u"day"_s).toString().isEmpty());
        QCOMPARE(r.at(1).toMap().value(u"kind"_s).toString(), u"project.updated"_s);
        QCOMPARE(r.at(2).toMap().value(u"kind"_s).toString(), u"task.claimed"_s);
        QVERIFY(!r.at(3).toMap().value(u"day"_s).toString().isEmpty());
        QCOMPARE(r.at(4).toMap().value(u"kind"_s).toString(), u"task.created"_s);
        QCOMPARE(r.at(5).toMap().value(u"kind"_s).toString(), u"task.closed"_s);
    }

    // The day the clocks go back has 25 hours and the day they go forward 23: still one day each.
    void a_day_is_a_calendar_day()
    {
        for (const QDate d : {QDate(2026, 3, 29), QDate(2026, 10, 25)}) {
            ActivityEngine e;
            e.onReply({{u"items"_s, QVariantList{
                makeItem(u"a1"_s, u"x"_s, u"task.created"_s, QDateTime(d, QTime(0, 20)).toSecsSinceEpoch()),
                makeItem(u"a2"_s, u"x"_s, u"task.closed"_s, QDateTime(d, QTime(23, 50)).toSecsSinceEpoch())}}});
            QCOMPARE(e.rows().size(), 3);
        }
    }

    // The controller is asked for 100 first, then 250, then 500, and no more.
    void load_more_steps_from_100_to_500()
    {
        ActivityEngine e;
        QCOMPARE(e.limit(), 100);
        e.loadMore();
        QCOMPARE(e.limit(), 250);
        e.loadMore();
        QCOMPARE(e.limit(), 500);
        e.loadMore();
        QCOMPARE(e.limit(), 500);
        QCOMPARE(e.maxLimit(), 500);
    }

    // The kind filter compares the kind, not its words.
    void the_kind_filter_keeps_that_kind()
    {
        ActivityEngine e;
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        e.onReply({{u"items"_s, QVariantList{makeItem(u"a1"_s, u"x"_s, u"task.created"_s, now - 10),
                                              makeItem(u"a2"_s, u"x"_s, u"project.created"_s, now - 20),
                                              makeItem(u"a3"_s, u"x"_s, u"member.added"_s, now - 30)}}});
        bool offered = false;
        for (const QVariant &k : e.kindModel())
            offered = offered || k.toMap().value(u"kind"_s).toString() == u"task.created"_s;
        QVERIFY(offered);
        e.setFilterKind(u"task.created"_s);
        const QVariantList only = entryRows(e.rows());
        QCOMPARE(only.size(), 1);
        QCOMPARE(only.first().toMap().value(u"kind"_s).toString(), u"task.created"_s);
        e.setFilterKind(QString());
        QCOMPARE(entryRows(e.rows()).size(), 3);
    }

    // A row about a card carries the card's id from the payload (never the activity entry's id), and no row puts an
    // id where a person reads.
    void a_card_row_carries_its_card_and_no_ids()
    {
        ActivityEngine e;
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        e.onReply({{u"items"_s, QVariantList{
            makeItem(u"act-1"_s, u"x"_s, u"task.closed"_s, now - 10, {{u"task_id"_s, u"tsk-abc"_s}}),
            makeItem(u"act-2"_s, u"x"_s, u"member.added"_s, now - 20, {{u"member_id"_s, u"mem-1"_s}}),
            makeItem(u"act-3"_s, u"x"_s, u"element.created"_s, now - 30, {{u"element_id"_s, u"el-1"_s}})}}});
        const QVariantList r = entryRows(e.rows());
        QCOMPARE(r.size(), 3);
        QCOMPARE(r.at(0).toMap().value(u"cardId"_s).toString(), u"tsk-abc"_s);
        QCOMPARE(r.at(1).toMap().value(u"cardId"_s).toString(), QString());
        for (const QVariant &v : e.rows()) {
            const QVariantMap m = v.toMap();
            QVERIFY2(!m.contains(u"maybeId"_s), "a row still carries an id to show");
            for (const char *shownKey : {"day", "person", "kindWord"})
                for (const QString &id : {u"tsk-abc"_s, u"mem-1"_s, u"el-1"_s, u"act-1"_s})
                    QVERIFY2(!m.value(QString::fromLatin1(shownKey)).toString().contains(id), qPrintable(id));
        }
    }

    // ---- the fake ------------------------------------------------------------------------------

    // The tab's fake answers its own route with limit 100 or more, read from the query string, and nothing else.
    void the_fake_owns_only_its_route()
    {
        const QJsonArray mine = apiGet(u"/api/projects/prj-taos/activity"_s, {{u"limit"_s, 100}}).toObject().value(u"items"_s).toArray();
        QCOMPARE(activityReqs().size(), 1);
        QCOMPARE(activityReqs().first().toObject().value(u"limit"_s).toInt(), 100);
        QStringList ids;
        double last = 1e12;
        for (const QJsonValue &v : mine) {
            ids << v.toObject().value(u"id"_s).toString();
            QVERIFY2(v.toObject().value(u"created_at"_s).toDouble() <= last, "not newest first");
            last = v.toObject().value(u"created_at"_s).toDouble();
        }
        QVERIFY2(ids.contains(u"act-1"_s) && ids.contains(u"ac-0"_s), qPrintable(ids.join(u' ')));   // its rows and the board's log
        // below 100, another verb or another route: the main fake's, not counted here
        QVERIFY(!apiGet(u"/api/projects/prj-taos/activity"_s, {{u"limit"_s, 20}}).toObject().value(u"items"_s).toArray().isEmpty());
        apiGet(u"/api/projects/prj-taos/tasks"_s);
        apiGet(u"/api/projects/prj-locked/activity"_s, {{u"limit"_s, 100}});
        QCOMPARE(activityReqs().size(), 1);
    }

    // ---- the page in the app -------------------------------------------------------------------

    // Nothing is asked before the tab shows; once it does the page loads, and the first row holds the seeded words
    // (a delegate that took the Loader's modelData would show empty rows without any error).
    void the_page_loads_when_it_becomes_active()
    {
        QQuickWindow *w = open();
        QVERIFY(w);
        QTest::qWait(300);
        QCOMPARE(activityReqs().size(), 0);
        pick(w, u"activity"_s);
        QVERIFY2(waitFor([&] { return !shownRows(w).isEmpty(); }, 10000), diag(w).constData());
        QCOMPARE(activityReqs().first().toObject().value(u"limit"_s).toInt(), 100);
        QCOMPARE(activityReqs().first().toObject().value(u"project_id"_s).toString(), u"prj-taos"_s);
        QCOMPARE(engine(w)->property("projectId").toString(), u"prj-taos"_s);
        const QStringList first = textsIn(shownRows(w).first());
        QVERIFY2(first.contains(u"taOS dev"_s) && first.contains(u"Task claimed"_s), qPrintable(first.join(u" | "_s)));
    }

    // Who did it, in words: the signed-in person (usr_1, who owns the project and is no member) reads "You", an agent
    // its registry name, a person the controller gives no name for "A project member", anyone else "Unknown". No id
    // is on screen. The person filter offers "You" once and keeps only those entries.
    void people_show_by_name_and_never_by_id()
    {
        control({{u"activity"_s, QJsonObject{{u"add"_s, QJsonObject{{u"prj-taos"_s, QJsonArray{QJsonObject{
                     {u"actor_id"_s, u"usr_gone_77"_s}, {u"kind"_s, u"project.updated"_s}, {u"payload"_s, QJsonObject()}}}}}}}}});
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        const QStringList want{u"Unknown"_s, u"taOS dev"_s, u"You"_s, u"hognek"_s, u"A project member"_s, u"taOS dev"_s};
        waitFor([&] { return peopleOf(w) == want; });
        QCOMPARE(peopleOf(w), want);
        const QString shown = textsIn(tab(w)).join(u" | "_s);
        QVERIFY2(shown.contains(u"You"_s) && shown.contains(u"A project member"_s), qPrintable(shown));
        for (const QString &id : {u"usr_1"_s, u"ct-maya"_s, u"ag-7f3a21"_s, u"usr_gone_77"_s})
            QVERIFY2(!shown.contains(id), qPrintable(id + u" in "_s + shown));

        const QList<int> you = choicesNamed(w, u"You"_s);
        QCOMPARE(you.size(), 1);
        QQuickItem *combo = byName(w, u"personFilter"_s);
        QVERIFY(combo);
        choose(combo, you.first());
        QVERIFY(waitFor([&] { return engine(w)->property("filterPerson").toString() == u"usr_1"_s; }));
        QCOMPARE(peopleOf(w), QStringList{u"You"_s});
        // an agent logged by its handle is the same person as by its canonical id
        const QList<int> dev = choicesNamed(w, u"taOS dev"_s);
        QCOMPARE(dev.size(), 1);
        choose(combo, dev.first());
        QVERIFY(waitFor([&] { return engine(w)->property("filterPerson").toString() == u"ag-7f3a21"_s; }));
        QCOMPARE(peopleOf(w), (QStringList{u"taOS dev"_s, u"taOS dev"_s}));
    }

    // Another person signs in while the tab is open: "You" moves to them at once and the names are asked for again.
    void another_person_signs_in()
    {
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        QObject *board = named(w, u"engine"_s);
        QCOMPARE(engine(w)->property("personId").toString(), board->property("currentUserId").toString());
        const int asked = memberReqs();
        engine(w)->setProperty("personId", u"ct-maya"_s);
        QCOMPARE(peopleOf(w), (QStringList{u"taOS dev"_s, u"Unknown"_s, u"hognek"_s, u"You"_s, u"taOS dev"_s}));
        QCOMPARE(choicesNamed(w, u"You"_s).size(), 1);
        QVERIFY2(waitFor([&] { return memberReqs() == asked + 1 && !engine(w)->property("loading").toBool(); }), diag(w).constData());
        QCOMPARE(peopleOf(w).at(3), u"You"_s);
    }

    // On the page, the chosen row of the kind filter keeps that kind.
    void the_kind_filter_keeps_that_kind_on_the_page()
    {
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        int at = -1;
        const QVariantList kinds = engine(w)->property("kindModel").toList();
        for (int i = 0; i < kinds.size(); ++i)
            if (kinds.at(i).toMap().value(u"kind"_s).toString() == u"member.added"_s)
                at = i;
        QVERIFY(at > 0);
        QQuickItem *combo = byName(w, u"kindFilter"_s);
        QVERIFY(combo);
        choose(combo, at);
        QVERIFY(waitFor([&] { return entryRows(rows(w)).size() == 1; }));
        QCOMPARE(entryRows(rows(w)).first().toMap().value(u"kind"_s).toString(), u"member.added"_s);
        QCOMPARE(engine(w)->property("filterKind").toString(), u"member.added"_s);
    }

    // Open and idle, the page asks nothing. A change on the board asks once, a burst of changes at most once every
    // two seconds, and a change that comes while a request runs leads to one more request.
    void nothing_is_requested_while_nothing_changes()
    {
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        const QString card = seededCard();
        QVERIFY(!card.isEmpty());
        QTest::qWait(2500);
        const int idle = activityReqs().size();
        QTest::qWait(4500);
        QCOMPARE(activityReqs().size(), idle);

        changeACard(card, u"First change"_s);
        QVERIFY2(waitFor([&] { return activityReqs().size() == idle + 1; }, 4000), diag(w).constData());
        QTest::qWait(2500);   // the two seconds are over
        const int before = activityReqs().size();
        QElapsedTimer t;
        t.start();
        QList<qint64> at;
        int seen = before;
        auto watchUntil = [&](qint64 ms) {   // note when each request comes, to the poll's 20 ms
            while (t.elapsed() < ms) {
                const int n = activityReqs().size();
                for (; seen < n; ++seen)
                    at << t.elapsed();
                QTest::qWait(20);
            }
        };
        for (int i = 0; i < 6; ++i) {
            changeACard(card, u"Burst %1"_s.arg(i));
            watchUntil(250 * (i + 1));
        }
        watchUntil(5500);
        QVERIFY2(!at.isEmpty(), "the burst asked nothing");
        QVERIFY2(at.size() <= 3, qPrintable(u"%1 requests for one burst"_s.arg(at.size())));
        for (int i = 1; i < at.size(); ++i)
            QVERIFY2(at.at(i) - at.at(i - 1) >= 1800, qPrintable(u"two requests %1 ms apart"_s.arg(at.at(i) - at.at(i - 1))));
        QVERIFY2(at.last() >= 1500, "the last change of the burst was dropped");

        // a change while the request runs
        control({{u"activity"_s, QJsonObject{{u"hold_ms"_s, QJsonObject{{u"prj-taos"_s, 1500}}}}}});
        QTest::qWait(2200);
        const int held = activityReqs().size();
        changeACard(card, u"While it runs 1"_s);
        QVERIFY(waitFor([&] { return engine(w)->property("loading").toBool(); }, 4000));
        changeACard(card, u"While it runs 2"_s);
        QVERIFY2(waitFor([&] { return activityReqs().size() >= held + 2; }, 8000), diag(w).constData());
    }

    // An entry that changes no card (a member removed) is not heard by the board: coming back to the tab asks once
    // more, keeps the rows on screen meanwhile, and shows the entry.
    void coming_back_to_the_tab_asks_once()
    {
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        QTest::qWait(2500);   // the two seconds after the first request are over
        const int before = activityReqs().size();
        pick(w, u"files"_s);
        QVERIFY(waitFor([&] { return !engine(w)->property("active").toBool(); }));
        control({{u"activity"_s, QJsonObject{{u"add"_s, QJsonObject{{u"prj-taos"_s, QJsonArray{QJsonObject{
                     {u"actor_id"_s, u"ct-maya"_s}, {u"kind"_s, u"member.removed"_s}, {u"payload"_s, QJsonObject{{u"member_id"_s, u"ag-gone99"_s}}}}}}}}}}});
        QTest::qWait(500);
        QCOMPARE(activityReqs().size(), before);   // away: nothing asked
        pick(w, u"activity"_s);
        bool flashed = false;
        QVERIFY2(waitFor([&] {
            QQuickItem *sk = byName(w, u"activitySkeleton"_s);
            flashed = flashed || (sk && sk->isVisible());
            return !entryRows(rows(w)).isEmpty() && entryRows(rows(w)).first().toMap().value(u"kind"_s).toString() == u"member.removed"_s;
        }, 5000), diag(w).constData());
        QVERIFY2(!flashed, "the skeleton covered the rows while the tab asked again");
        QTest::qWait(2500);
        QCOMPARE(activityReqs().size(), before + 1);
    }

    // A refresh keeps the rows on screen (no skeleton, no flash) and the list where the person left it.
    void the_list_keeps_its_place_on_refresh()
    {
        QJsonArray more;
        for (int i = 0; i < 40; ++i)
            more << QJsonObject{{u"actor_id"_s, u"hognek"_s}, {u"kind"_s, u"entry.updated"_s}, {u"payload"_s, QJsonObject()},
                                {u"created_at"_s, double(QDateTime::currentSecsSinceEpoch() - 3000 - i)}};
        control({{u"activity"_s, QJsonObject{{u"add"_s, QJsonObject{{u"prj-taos"_s, more}}}}}});
        QQuickWindow *w = openActivity(1280, 820);
        QVERIFY2(w, "the Activity tab did not load");
        const QString card = seededCard();
        QQuickItem *list = byName(w, u"activityList"_s);
        QVERIFY(list);
        QVERIFY(waitFor([&] { return list->property("contentHeight").toDouble() > list->height() + 400; }));
        list->setProperty("contentY", 300.0);
        QTest::qWait(2500);
        control({{u"activity"_s, QJsonObject{{u"hold_ms"_s, QJsonObject{{u"prj-taos"_s, 600}}}}}});
        const int before = activityReqs().size();
        changeACard(card, u"Refresh"_s);
        bool flashed = false;
        QVERIFY(waitFor([&] {
            QQuickItem *sk = byName(w, u"activitySkeleton"_s);
            flashed = flashed || (sk && sk->isVisible()) || !list->isVisible();
            return activityReqs().size() > before && !engine(w)->property("loading").toBool()
                && entryRows(rows(w)).first().toMap().value(u"kind"_s).toString() == u"task.updated"_s;
        }, 8000));
        QTest::qWait(200);
        QVERIFY2(!flashed, "the list went away while it was asked again");
        QCOMPARE(list->property("contentY").toDouble(), 300.0);
    }

    // A row about a card shows the card's title (never an id) and opens that card; a row without a card cannot be
    // pressed. The row takes the press itself, and leaves Escape to the page. Its glyph comes from the kind.
    void a_card_row_opens_that_card()
    {
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        const QString card = seededCard();
        QObject *board = named(w, u"engine"_s);
        QVariantMap info;
        QMetaObject::invokeMethod(board, "cardInfo", Q_RETURN_ARG(QVariantMap, info), Q_ARG(QString, card));
        const QString title = info.value(u"title"_s).toString();
        QVERIFY(!title.isEmpty());

        QQuickItem *row = rowFor(w, u"task.claimed"_s);
        QVERIFY(row);
        const QStringList texts = textsIn(row);
        QVERIFY2(texts.contains(title), qPrintable(texts.join(u" | "_s)));
        for (QQuickItem *r : shownRows(w))
            for (const QString &t : textsIn(r))
                QVERIFY2(!t.contains(card) && !t.contains(u"act-1"_s) && !t.contains(u"ac-0"_s) && !t.contains(u"ls-1"_s), qPrintable(t));
        QQuickItem *glyph = findItem(row, [](QQuickItem *i) { return i->objectName() == u"kindGlyph"_s; });
        QVERIFY(glyph);
        QCOMPARE(glyph->property("name").toString(), u"check"_s);

        QKeyEvent esc(QEvent::KeyPress, Qt::Key_Escape, Qt::NoModifier);
        QCoreApplication::sendEvent(row, &esc);
        QVERIFY2(!esc.isAccepted(), "the row swallowed Escape");

        QQuickItem *plain = rowFor(w, u"member.added"_s);
        QVERIFY(plain);
        clickItem(w, plain);
        QTest::qWait(300);
        QCOMPARE(board->property("selectedCardId").toString(), QString());
        QCOMPARE(named(w, u"tabRegistry"_s)->property("currentId").toString(), u"activity"_s);

        QTest::mousePress(w, Qt::LeftButton, {}, centre(row));
        QVERIFY2(row->property("down").toBool(), "something over the row took the press");
        QTest::mouseRelease(w, Qt::LeftButton, {}, centre(row));
        QVERIFY(waitFor([&] { return board->property("selectedCardId").toString() == card; }));
        // the card opens where cards open: the board, with its inspector
        QVERIFY(waitFor([&] { return named(w, u"tabRegistry"_s)->property("currentId").toString() == u"board"_s; }));
    }

    // One column: the filters, the list, then Load more under it; the page draws no second title, and the skeleton
    // stays away from the error state.
    void the_page_is_one_column()
    {
        QJsonArray extra;   // more than the first 100, so there is more to load
        for (int i = 0; i < 120; ++i)
            extra << QJsonObject{{u"actor_id"_s, u"hognek"_s}, {u"kind"_s, u"entry.updated"_s}, {u"payload"_s, QJsonObject()},
                                {u"created_at"_s, double(QDateTime::currentSecsSinceEpoch() - 4000 - i)}};
        control({{u"activity"_s, QJsonObject{{u"add"_s, QJsonObject{{u"prj-taos"_s, extra}}}}}});
        QQuickWindow *w = openActivity();
        QVERIFY2(w, "the Activity tab did not load");
        int titles = 0;
        for (const QString &t : textsIn(tab(w)))
            titles += t == u"Activity"_s;
        QVERIFY2(titles <= 1, qPrintable(u"the title is drawn %1 times"_s.arg(titles)));
        QQuickItem *list = byName(w, u"activityList"_s);
        QQuickItem *more = shown(w, u"loadMore"_s);
        QQuickItem *filters = byName(w, u"personFilter"_s);
        QVERIFY(list && more && filters);
        // Load more shows up with the answer; the list gives it its room in the next layout pass
        QVERIFY2(waitFor([&] { return more->mapToScene({0, 0}).y() >= list->mapToScene({0, list->height()}).y() - 1; }), "Load more is not under the list");
        const qreal listTop = list->mapToScene({0, 0}).y();
        QVERIFY2(filters->mapToScene({0, filters->height()}).y() <= listTop + 1, "the filters are not above the list");
        QVERIFY2(more->mapToScene({0, more->height()}).y() <= w->height() + 1, "Load more is off the page");

        control({{u"forbid"_s, QJsonArray{u"prj-taos"_s}}});
        QMetaObject::invokeMethod(engine(w), "fetch");
        QVERIFY2(waitFor([&] { return !engine(w)->property("errorText").toString().isEmpty(); }), diag(w).constData());
        QQuickItem *sk = byName(w, u"activitySkeleton"_s);
        QVERIFY2(!sk || !sk->isVisible(), "the skeleton covers the error");
    }

    // A project change while a request runs throws the old answer away, and the page follows the new project.
    void a_project_change_drops_the_old_answer()
    {
        control({{u"activity"_s, QJsonObject{{u"hold_ms"_s, QJsonObject{{u"prj-taos"_s, 1500}}}}}});
        QQuickWindow *w = open();
        QVERIFY(w);
        pick(w, u"activity"_s);
        QVERIFY(waitFor([&] { return engine(w) && engine(w)->property("loading").toBool(); }));
        QMetaObject::invokeMethod(named(w, u"engine"_s), "selectProject", Q_ARG(QString, u"prj-site"_s));
        QVERIFY2(waitFor([&] { return engine(w) && engine(w)->property("projectId").toString() == u"prj-site"_s; }), diag(w).constData());
        pick(w, u"activity"_s);   // a new project opens on its board
        QElapsedTimer t;
        t.start();
        bool mixed = false;
        while (t.elapsed() < 3000) {
            for (const QVariant &r : entryRows(rows(w)))
                mixed = mixed || r.toMap().value(u"kind"_s).toString() != u"element.created"_s;
            QTest::qWait(20);
        }
        QVERIFY2(!mixed, "the old project's answer landed on the new project");
        QCOMPARE(entryRows(rows(w)).size(), 1);
    }
};

QTEST_MAIN(TstProjectsActivity)
#include "tst_projects_activity.moc"

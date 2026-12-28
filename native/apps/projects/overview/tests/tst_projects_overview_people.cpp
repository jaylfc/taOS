// SPDX-License-Identifier: AGPL-3.0-or-later
// Who does the work, and what just happened, on the Overview tab.
// Names come from the project's members and the agent registry. Recent rows are written sentences, and a card row opens that card.
#include <algorithm>

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QKeyEvent>
#include <QSignalSpy>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

namespace {
QStringList textsIn(QQuickItem *root)
{
    QStringList out;
    if (!root)
        return out;
    for (QQuickItem *i : findItems(root, [](QQuickItem *i) { return i->isVisible() && i->property("text").isValid(); })) {
        const QString t = i->property("text").toString();
        if (!t.isEmpty())
            out << t;
    }
    return out;
}
QList<QQuickItem *> rowsNamed(QQuickItem *root, const QString &name)
{
    QList<QQuickItem *> out = findItems(root, [&](QQuickItem *i) {
        return i->objectName() == name && i->isVisible() && i->height() > 0;
    });
    std::sort(out.begin(), out.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene(QPointF(0, 0)).y() < b->mapToScene(QPointF(0, 0)).y(); });
    return out;
}
} // namespace

class TstProjectsOverviewPeople : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;
    QString m_plug;

    QJsonObject control(const QJsonObject &o)
    {
        return jsonOf(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact)));
    }
    static QObject *named(QQuickWindow *w, const QString &n)
    {
        return w->objectName() == n ? w : w->findChild<QObject *>(n, Qt::FindChildrenRecursively);
    }
    static QQuickItem *card(QQuickWindow *w, const QString &n) { return byName(w, n); }
    static QObject *board(QQuickWindow *w) { return named(w, u"engine"_s); }
    static QObject *registry(QQuickWindow *w) { return named(w, u"tabRegistry"_s); }
    static QString tabId(QQuickWindow *w) { return registry(w) ? registry(w)->property("currentId").toString() : QString(); }

    QQuickWindow *open(int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = board(w);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 20000))
            return nullptr;
        if (!waitFor([&] { return tabId(w) == u"overview"_s && shown(w, u"overviewTab"_s) != nullptr; }, 10000))
            return nullptr;
        return w;
    }
    QQuickItem *people(QQuickWindow *w)
    {
        if (!waitFor([&] { return shown(w, u"peopleCard"_s) != nullptr; }, 10000))
            return nullptr;
        return shown(w, u"peopleCard"_s);
    }
    QQuickItem *recent(QQuickWindow *w)
    {
        if (!waitFor([&] { return shown(w, u"recentCard"_s) != nullptr; }, 10000))
            return nullptr;
        return shown(w, u"recentCard"_s);
    }
    // Every row of the recent list, top to bottom, once it is whole; empty if it never is. The list builds only
    // its first row while it is hidden, and the rest in the layout pass after it shows, so one row is not the list.
    static QList<QQuickItem *> wholeRecentList(QQuickWindow *w, int ms = 10000)
    {
        QList<QQuickItem *> rows;
        const bool whole = waitFor([&] {
            QQuickItem *c = card(w, u"recentCard"_s);
            QObject *e = c ? c->findChild<QObject *>(u"recentEngine"_s) : nullptr;
            if (!e || e->property("recentState").toString() != u"ready"_s)
                return false;
            const QVariantList said = e->property("recent").toList();
            rows = rowsNamed(c, u"recentRow"_s);
            if (said.isEmpty() || rows.size() != said.size())
                return false;
            for (qsizetype i = 0; i < rows.size(); ++i)
                if (rows.at(i)->property("sentence") != said.at(i).toMap().value(u"sentence"_s))
                    return false;
            return true;
        }, ms);
        return whole ? rows : QList<QQuickItem *>();
    }
    // The row whose sentence is exactly `sentence`, once the list has settled.
    QQuickItem *recentRow(QQuickWindow *w, const QString &sentence)
    {
        QQuickItem *found = nullptr;
        if (!waitFor([&] {
                found = nullptr;
                for (QQuickItem *r : rowsNamed(card(w, u"recentCard"_s), u"recentRow"_s))
                    if (r->property("sentence").toString() == sentence)
                        found = r;
                return found != nullptr;
            }, 10000))
            return nullptr;
        return found;
    }
    QString titleOf(QQuickWindow *w, const QString &cardId)
    {
        QVariantMap info;
        if (!board(w))
            return {};
        QMetaObject::invokeMethod(board(w), "cardInfo", Q_RETURN_ARG(QVariantMap, info), Q_ARG(QString, cardId));
        return info.value(u"title"_s).toString();
    }
    static QJsonObject member(const char *actor, int claims, int closes)
    {
        return {{u"actor"_s, QString::fromLatin1(actor)}, {u"claims"_s, claims}, {u"closes"_s, closes}, {u"total"_s, claims + closes}};
    }
    void board_of(const QJsonArray &rows) { control({{u"peoplecard"_s, QJsonObject{{u"leaderboard"_s, rows}}}}); }
    void set(const QString &knob, const QJsonValue &value) { control({{u"peoplecard"_s, QJsonObject{{knob, value}}}}); }
    // "name claims/closes" of every row of the table, top to bottom.
    static QStringList table(QQuickWindow *w)
    {
        QStringList out;
        for (QQuickItem *r : rowsNamed(card(w, u"peopleCard"_s), u"peopleRow"_s))
            out << u"%1 %2/%3"_s.arg(r->property("memberName").toString(), r->property("claimsText").toString(),
                                     r->property("closesText").toString());
        return out;
    }
    static QStringList sentences(QQuickWindow *w)
    {
        QStringList out;
        for (QQuickItem *r : rowsNamed(card(w, u"recentCard"_s), u"recentRow"_s))
            out << r->property("sentence").toString();
        return out;
    }
    // The card the newest "task.claimed" row is about: the seeded feed's first open card.
    QString claimedCard(QQuickWindow *w)
    {
        for (QQuickItem *r : rowsNamed(card(w, u"recentCard"_s), u"recentRow"_s)) {
            if (r->property("sentence").toString().contains(u" claimed "_s) && r->property("opens").toBool())
                return r->property("cardId").toString();
        }
        return {};
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        // The shared overview fake answers community/stats with {"items": []} and is not this card's file.
        // A plug-in under /dev/shm sorts before that fake, so this test answers the leaderboard itself.
        m_plug = u"/dev/shm/taos-ov-people-%1"_s.arg(QCoreApplication::applicationPid());
        QDir plugTests(m_plug + u"/tests"_s);
        QVERIFY2(plugTests.mkpath(u"."_s), "could not create the people-card fake plug-in");
        QFile py(plugTests.filePath(u"fake_peoplecard.py"_s));
        QVERIFY2(py.open(QIODevice::WriteOnly), "could not write the people-card fake plug-in");
        py.write(R"PY(# SPDX-License-Identifier: AGPL-3.0-or-later
import time

DEFAULT = [{"actor": "ag-7f3a21", "claims": 4, "closes": 2, "total": 6},
           {"actor": "no-such-member", "claims": 1, "closes": 3, "total": 4}]
S = {}


def seed():
    S.clear()
    S.update(leaderboard=DEFAULT, fail=False, unreadable=False, fail_recent=False, delay_ms=0)


seed()


def control(b):
    S.update(b.get("peoplecard") or {})


def handle(handler, verb, path, query, body):
    parts = [x for x in path.split("?", 1)[0].split("/") if x]
    if verb != "GET" or len(parts) < 4 or parts[0] != "api" or parts[1] != "projects":
        return False
    if parts[3:] == ["activity"] and S["fail_recent"] and query.get("limit") == "20":
        handler.send_json({"error": "activity unavailable"}, 500)
        return True
    if parts[3:] == ["activity"] and S["delay_ms"] and query.get("limit") == "20":
        time.sleep(S["delay_ms"] / 1000.0)
        return False
    if parts[3:] != ["community", "stats"]:
        return False
    if S["delay_ms"]:
        time.sleep(S["delay_ms"] / 1000.0)
    if S["fail"]:
        handler.send_json({"error": "stats unavailable"}, 500)
        return True
    if S["unreadable"]:
        handler.send_json({"project_id": parts[2]})
        return True
    handler.send_json({"project_id": parts[2], "status_counts": {}, "leaderboard": S["leaderboard"]})
    return True
)PY");
        py.close();
        qputenv("TAOS_PROJECTS_FAKE_PLUGINS", m_plug.toUtf8());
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
        if (!m_plug.isEmpty())
            QDir(m_plug).removeRecursively();
    }
    void init()
    {
        m_host->unload();
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}});
        control({{u"overview"_s, QJsonObject{{u"delay_ms"_s, 0}, {u"fail_decisions"_s, false}, {u"fail_stats"_s, false}, {u"pending"_s, 2}}}});
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }

    // The leaderboard actor ag-7f3a21 is the registry's "taOS dev", never the id.
    void names_come_from_the_registry()
    {
        QQuickWindow *w = open();
        QVERIFY2(w, "the overview did not open");
        QQuickItem *c = people(w);
        QVERIFY2(c, "the people card is not on the overview");
        QVERIFY2(waitFor([&] { return rowsNamed(c, u"peopleRow"_s).size() >= 2; }, 10000), "the people table did not fill");
        const QList<QQuickItem *> rows = rowsNamed(c, u"peopleRow"_s);
        QCOMPARE(rows.at(0)->property("memberName").toString(), u"taOS dev"_s);
        QCOMPARE(rows.at(0)->property("claims").toInt(), 4);
        QCOMPARE(rows.at(0)->property("closes").toInt(), 2);
        const QStringList texts = textsIn(c);
        QVERIFY2(texts.contains(u"taOS dev"_s), qPrintable(texts.join(u" | "_s)));
        QVERIFY2(texts.contains(u"From the last 500 board events."_s), qPrintable(texts.join(u" | "_s)));
        for (const QString &t : texts)
            QVERIFY2(!t.contains(u"ag-7f3a21"_s) && !t.contains(u"taos-dev"_s), qPrintable(t));
    }

    // An actor the registry does not know reads "Unknown member", and the id is not a label.
    void an_unknown_id_is_unknown_member()
    {
        QQuickWindow *w = open();
        QVERIFY2(w, "the overview did not open");
        QQuickItem *c = people(w);
        QVERIFY2(c, "the people card is not on the overview");
        QVERIFY2(waitFor([&] { return rowsNamed(c, u"peopleRow"_s).size() >= 2; }, 10000), "the people table did not fill");
        QQuickItem *unknown = nullptr;
        for (QQuickItem *r : rowsNamed(c, u"peopleRow"_s))
            if (r->property("memberName").toString() == u"Unknown member"_s)
                unknown = r;
        QVERIFY2(unknown, "no row reads Unknown member");
        QCOMPARE(unknown->property("claims").toInt(), 1);
        QCOMPARE(unknown->property("closes").toInt(), 3);
        QVERIFY2(textsIn(unknown).contains(u"Unknown member"_s), qPrintable(textsIn(unknown).join(u" | "_s)));
        for (const QString &t : textsIn(c))
            QVERIFY2(!t.contains(u"no-such-member"_s), qPrintable(t));
        QCOMPARE(unknown->property("claimsText").toString(), u"1"_s);
        QCOMPARE(unknown->property("closesText").toString(), u"3"_s);
    }

    // A recent row reads as a sentence: the registry name, the activity word, and the card's title. Not the id.
    void recent_rows_read_as_sentences()
    {
        QQuickWindow *w = open();
        QVERIFY2(w, "the overview did not open");
        QQuickItem *c = recent(w);
        QVERIFY2(c, "the recent card is not on the overview");
        QVERIFY2(!wholeRecentList(w).isEmpty(), "the recent list did not fill");
        const QString id = claimedCard(w);
        QVERIFY2(!id.isEmpty(), "no claimed card row");
        const QString title = titleOf(w, id);
        QVERIFY2(!title.isEmpty(), "the board has no title for the claimed card");
        const QString sentence = u"taOS dev claimed "_s + title;
        QQuickItem *row = recentRow(w, sentence);
        QStringList seen;
        for (QQuickItem *r : rowsNamed(c, u"recentRow"_s))
            seen << r->property("sentence").toString();
        QVERIFY2(row, qPrintable(u"missing sentence [%1] among [%2]"_s.arg(sentence, seen.join(u" || "_s))));
        QVERIFY(!sentence.contains(id));
        QVERIFY2(!row->property("sentence").toString().contains(id), qPrintable(row->property("sentence").toString()));
        QVERIFY(textsIn(row).contains(sentence));
        // A row that is not about a card still reads as words, with no id in it.
        bool plain = false;
        for (QQuickItem *r : rowsNamed(c, u"recentRow"_s)) {
            if (r->property("opens").toBool())
                continue;
            const QString s = r->property("sentence").toString();
            QVERIFY2(!s.contains(u'.') && !s.contains(u"ct-maya"_s) && !s.contains(u"usr_1"_s) && !s.contains(u"ls-1"_s), qPrintable(s));
            QVERIFY2(s == u"A project member added a member"_s || s == u"taOS dev created a list"_s, qPrintable(s));
            plain = true;
        }
        QVERIFY2(plain, "a row that is not a card has no sentence");
    }

    // Enter on a card row opens that card on the board. A row with no card does not. Escape is left to the page.
    // A card id the board has no title for still opens, and the id is not the sentence.
    void a_card_row_opens_the_card()
    {
        QJsonObject untitled{{u"id"_s, u"act-untitled"_s},
                             {u"actor_id"_s, u"ag-7f3a21"_s},
                             {u"kind"_s, u"task.closed"_s},
                             {u"payload"_s, QJsonObject{{u"task_id"_s, u"task-9"_s}}},
                             {u"created_at"_s, 4000000000.0}};
        control({{u"activity"_s, QJsonObject{{u"add"_s, QJsonObject{{u"prj-taos"_s, QJsonArray{untitled}}}}}}});
        QQuickWindow *w = open();
        QVERIFY2(w, "the overview did not open");
        QVERIFY2(recent(w), "the recent card is not on the overview");
        QVERIFY2(!wholeRecentList(w).isEmpty(), "the recent list did not fill");
        const QString bare = u"taOS dev closed a card"_s;
        QQuickItem *bareRow = recentRow(w, bare);
        QVERIFY2(bareRow, qPrintable(u"no row for [%1]"_s.arg(bare)));
        QCOMPARE(bareRow->property("cardId").toString(), u"task-9"_s);
        QVERIFY2(bareRow->property("opens").toBool(), "a card id without a title does not open");
        QVERIFY(!bareRow->property("sentence").toString().contains(u"task-9"_s));
        const QString id = claimedCard(w);
        QVERIFY(!id.isEmpty());
        const QString title = titleOf(w, id);
        const QString sentence = u"taOS dev claimed "_s + title;
        QQuickItem *row = recentRow(w, sentence);
        QVERIFY2(row, qPrintable(u"no row for [%1]"_s.arg(sentence)));
        QVERIFY(row->property("opens").toBool());
        QVERIFY(row->height() >= 40);

        QQuickItem *plain = nullptr;
        for (QQuickItem *r : rowsNamed(card(w, u"recentCard"_s), u"recentRow"_s))
            if (!r->property("opens").toBool())
                plain = r;
        QVERIFY(plain);
        plain->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Return);
        QTest::qWait(200);
        QCOMPARE(board(w)->property("selectedCardId").toString(), QString());
        QCOMPARE(tabId(w), u"overview"_s);

        row->forceActiveFocus();
        QVERIFY2(row->hasActiveFocus(), "the row did not take focus");
        QQuickItem *ring = findItem(row, [](QQuickItem *i) { return i->objectName() == u"focusRing"_s; });
        QVERIFY2(ring && ring->isVisible(), "no focus ring on the row");
        QKeyEvent esc(QEvent::KeyPress, Qt::Key_Escape, Qt::NoModifier);
        QCoreApplication::sendEvent(row, &esc);
        QVERIFY2(!esc.isAccepted(), "the row swallowed Escape");
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return board(w)->property("selectedCardId").toString() == id; }, 5000), "Enter did not open the card");
        QVERIFY2(waitFor([&] { return tabId(w) == u"board"_s; }, 5000), qPrintable(u"tab is %1"_s.arg(tabId(w))));

        // The same key opens a card the board has not titled. The sentence stays free of the id.
        QVERIFY(QMetaObject::invokeMethod(registry(w), "show", Q_ARG(QVariant, u"overview"_s)));
        QVERIFY2(waitFor([&] { return tabId(w) == u"overview"_s; }, 5000), "did not return to the overview");
        QVERIFY2(recent(w), "the recent card did not come back");
        bareRow = recentRow(w, bare);
        QVERIFY2(bareRow, qPrintable(u"the untitled row did not come back [%1]"_s.arg(bare)));
        QVERIFY(bareRow->property("opens").toBool());
        bareRow->forceActiveFocus();
        QVERIFY2(bareRow->hasActiveFocus(), "the untitled card row did not take focus");
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return board(w)->property("selectedCardId").toString() == u"task-9"_s; }, 5000),
                 "Enter did not open the card that has no title");
        QVERIFY2(waitFor([&] { return tabId(w) == u"board"_s; }, 5000), qPrintable(u"tab is %1"_s.arg(tabId(w))));
    }

    // The person who is signed in is not in the agent registry, and is never a stranger.
    void the_signed_in_person_reads_you()
    {
        board_of({member("usr_1", 2, 1)});
        QQuickWindow *w = open();
        QVERIFY2(w && people(w) && recent(w), "the cards are not on the overview");
        QVERIFY2(waitFor([&] { return table(w) == QStringList{u"You 2/1"_s}; }, 8000), qPrintable(table(w).join(u" | "_s)));
        QVERIFY2(wholeRecentList(w, 8000).size() >= 3, "the recent list did not fill");
        const QString all = sentences(w).join(u" || "_s);
        QVERIFY2(all.contains(u"You created "_s), qPrintable(all));
    }

    // A member the registry does not name is a project member; only a real stranger is unknown.
    void a_member_without_a_registry_name_is_a_project_member()
    {
        board_of({member("ct-maya", 3, 1), member("no-such-member", 1, 0)});
        QQuickWindow *w = open();
        QVERIFY2(w && people(w) && recent(w), "the cards are not on the overview");
        const QStringList want{u"A project member 3/1"_s, u"Unknown member 1/0"_s};
        QVERIFY2(waitFor([&] { return table(w) == want; }, 8000), qPrintable(table(w).join(u" | "_s)));
        QVERIFY2(waitFor([&] { return sentences(w).contains(u"A project member added a member"_s); }),
                 qPrintable(sentences(w).join(u" || "_s)));
    }

    // The board logs an agent by handle or by id: one agent, one row, summed before the order is made.
    void handle_and_id_are_one_row()
    {
        board_of({member("ct-maya", 4, 1), member("ag-7f3a21", 2, 1), member("taos-dev", 2, 1)});
        QQuickWindow *w = open();
        QVERIFY2(w && people(w), "the people card is not on the overview");
        const QStringList want{u"taOS dev 4/2"_s, u"A project member 4/1"_s};
        QVERIFY2(waitFor([&] { return table(w) == want; }, 8000), qPrintable(table(w).join(u" | "_s)));
    }

    // One failed answer does not take the names off a page that was fine.
    void a_failed_name_refresh_keeps_the_names()
    {
        QQuickWindow *w = open();
        QVERIFY2(w && people(w), "the people card is not on the overview");
        QVERIFY(waitFor([&] { return table(w).value(0) == u"taOS dev 4/2"_s; }, 8000));
        control({{u"members"_s, QJsonObject{{u"registry_fails"_s, true}}}});
        board_of({member("ag-7f3a21", 9, 2)});      // shows that the new answers arrived
        QVERIFY(QMetaObject::invokeMethod(card(w, u"peopleCard"_s)->findChild<QObject *>(u"peopleEngine"_s), "refresh"));
        QVERIFY2(waitFor([&] { return table(w).value(0).endsWith(u" 9/2"_s); }, 8000), qPrintable(table(w).join(u" | "_s)));
        QCOMPARE(table(w).value(0), u"taOS dev 9/2"_s);
        QVERIFY2(!shown(w, u"peopleNamesNote"_s), "the page has its names and says they could not be loaded");
    }

    void try_again_shows_loading_data()
    {
        QTest::addColumn<QString>("which");
        QTest::addColumn<QString>("knob");
        QTest::newRow("people") << u"people"_s << u"fail"_s;
        QTest::newRow("recent") << u"recent"_s << u"fail_recent"_s;
    }
    void try_again_shows_loading()
    {
        QFETCH(QString, which);
        QFETCH(QString, knob);
        set(knob, true);
        QQuickWindow *w = open();
        QVERIFY2(w, "the overview did not open");
        QVERIFY(waitFor([&] { return shown(w, which + u"Error"_s) != nullptr; }, 10000));
        set(knob, false);
        set(u"delay_ms"_s, 1500);
        QQuickItem *retry = shown(w, which + u"Retry"_s);
        QVERIFY(retry && QMetaObject::invokeMethod(retry, "clicked"));
        QVERIFY2(waitFor([&] { return shown(w, which + u"Loading"_s) && !shown(w, which + u"Error"_s); }, 800),
                 "Try again shows nothing");
        QVERIFY(waitFor([&] { return !shown(w, which + u"Loading"_s); }, 10000));
        set(u"delay_ms"_s, 0);
    }

    // The same state with another reason says the new reason.
    void a_new_reason_reaches_the_card()
    {
        set(u"fail"_s, true);
        QQuickWindow *w = open();
        QVERIFY2(w, "the overview did not open");
        QObject *e = card(w, u"peopleCard"_s)->findChild<QObject *>(u"peopleEngine"_s);
        QVERIFY(waitFor([&] { return e->property("peopleState").toString() == u"error"_s; }, 10000));
        QSignalSpy told(e, SIGNAL(stateChanged()));
        set(u"fail"_s, false);
        set(u"unreadable"_s, true);
        QVERIFY(QMetaObject::invokeMethod(e, "refresh"));
        QVERIFY2(waitFor([&] { return told.count() > 0 && e->property("peopleError").toString().startsWith(u"Could not read"_s); }, 8000),
                 qPrintable(u"%1 signals, %2"_s.arg(told.count()).arg(e->property("peopleError").toString())));
    }

    // The rows of the table do nothing: the table is one Tab stop, and the arrows move inside it.
    void the_table_is_one_tab_stop()
    {
        board_of({member("ag-7f3a21", 4, 2), member("ct-maya", 3, 1), member("no-such-member", 1, 0)});
        QQuickWindow *w = open();
        QVERIFY2(w && people(w), "the people card is not on the overview");
        QVERIFY(waitFor([&] { return table(w).size() == 3; }, 8000));
        const QList<QQuickItem *> rows = rowsNamed(card(w, u"peopleCard"_s), u"peopleRow"_s);
        const auto inTable = [&] { return rows.indexOf(w->activeFocusItem()); };
        rows.first()->forceActiveFocus(Qt::TabFocusReason);
        QCOMPARE(inTable(), 0);
        QTest::keyClick(w, Qt::Key_Tab);
        QVERIFY2(inTable() < 0, "Tab stays in the table");
        QTest::keyClick(w, Qt::Key_Backtab, Qt::ShiftModifier);
        QCOMPARE(inTable(), 0);
        QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(inTable(), 1);
        QTest::keyClick(w, Qt::Key_Down);
        QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(inTable(), 2);
        QTest::keyClick(w, Qt::Key_Up);
        QCOMPARE(inTable(), 1);
        QQuickItem *ring = findItem(rows.at(1), [](QQuickItem *i) { return i->objectName() == u"focusRing"_s; });
        QVERIFY2(ring && ring->isVisible(), "no focus ring on the row");
        // the row left for stays the stop
        QTest::keyClick(w, Qt::Key_Tab);
        QVERIFY(inTable() < 0);
        QTest::keyClick(w, Qt::Key_Backtab, Qt::ShiftModifier);
        QCOMPARE(inTable(), 1);
    }

    // In the list of what happened, the arrows move the focus from row to row.
    void the_arrows_move_in_the_recent_list()
    {
        QQuickWindow *w = open();
        QVERIFY2(w && recent(w), "the recent card is not on the overview");
        const QList<QQuickItem *> rows = wholeRecentList(w, 8000);
        QVERIFY2(rows.size() >= 3, "the recent list did not fill");
        rows.first()->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(rows.indexOf(w->activeFocusItem()), 1);
        QTest::keyClick(w, Qt::Key_Up);
        QCOMPARE(rows.indexOf(w->activeFocusItem()), 0);
    }
};

QTEST_MAIN(TstProjectsOverviewPeople)
#include "tst_projects_overview_people.moc"

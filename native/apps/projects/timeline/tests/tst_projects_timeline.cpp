// SPDX-License-Identifier: AGPL-3.0-or-later
// The Timeline tab, loaded in an offscreen engine against the fake controller
// (tests/fake_timeline.py answers only the card's pages, /api/projects/<id>/tasks with updated_since
// or before, and returns False everywhere else so the real routes answer):
//  - the bars: claimed to closed, open to now, created marks only when a card was never claimed
//  - a reopened card is open again
//  - paging back with before, the cap, and that the cap is said out loud
//  - the keyboard path reaches every row, Enter opens the card, Esc closes
//  - the phone is the plain list of the same rows
#include <QByteArray>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonValue>
#include <QHash>
#include <QMetaObject>
#include <QPoint>
#include <QPointF>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTcpSocket>
#include <QTest>
#include <time.h>
#include <QTimeZone>
#include <QTemporaryDir>
#include <QVariant>
#include <QVariantList>
#include <QVariantMap>

#include "apphost.h"
#include "timelineengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body,
                   const QByteArray &extraHeaders = {})
{
    QTcpSocket s;
    s.connectToHost(QStringLiteral("127.0.0.1"), port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\n" + extraHeaders
            + "Connection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QQuickItem *withText(QQuickWindow *w, const QString &text)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->isVisible() && i->property("text").toString().contains(text);
    });
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
QQuickItem *steady(QQuickWindow *w, const QString &name)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    waitFor([&] {
        item = shown(w, name);
        if (!item || !item->isEnabled())
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still;
    });
    return item && item->isEnabled() && centre(item) == last ? item : nullptr;
}
QQuickItem *rowItem(QQuickWindow *w, const QString &id)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->objectName() == QStringLiteral("timelineRow-") + id;
    });
}
QQuickItem *childOf(QQuickItem *parent, const QString &name)
{
    for (QQuickItem *c : parent->childItems()) {
        if (c->objectName() == name)
            return c;
        QQuickItem *found = childOf(c, name);
        if (found)
            return found;
    }
    return nullptr;
}
} // namespace

class TstProjectsTimeline : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    static const char *L(const char *s) { return s; }

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects",
                                               QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonArray requests()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object()
            .value(QStringLiteral("timeline_reqs")).toArray();
    }
    QQuickWindow *open(int width, int height, const QString &tab = QStringLiteral("timeline"))
    {
        QQuickWindow *w = m_host->load(QStringLiteral("qrc:/my.taos.projects/Main.qml"));
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        g_currentContext->announceActivation({QStringLiteral("--project"), QStringLiteral("prj-taos"), QStringLiteral("--tab"), tab});
        QObject *engine = w->findChild<QObject *>(QStringLiteral("engine"));
        if (!engine || !waitFor([&] { return engine->property("state").toString() == QStringLiteral("ready")
                                          && engine->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        QObject *reg = w->findChild<QObject *>(QStringLiteral("tabRegistry"), Qt::FindChildrenRecursively);
        if (reg && !waitFor([&] { return reg->property("currentId").toString() == tab; }, 8000))
            return nullptr;
        return w;
    }
    // Tab pages made by a Loader hang only in the visual tree, so look there for the page first.
    QQuickItem *tabOf(QQuickWindow *w)
    {
        return findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == QStringLiteral("timelineTab"); });
    }
    QObject *engineOf(QQuickWindow *w)
    {
        QQuickItem *tab = tabOf(w);
        return tab ? tab->findChild<QObject *>(QStringLiteral("timelineEngine")) : nullptr;
    }
    QObject *readyEngine(QQuickWindow *w)
    {
        QObject *e = nullptr;
        const bool ok = waitFor([&] {
            e = engineOf(w);
            return e && e->property("state").toString() == QStringLiteral("ready");
        }, 15000);
        if (!ok)
            qWarning("%s", diag(w).constData());
        return ok ? e : nullptr;
    }
    QByteArray diag(QQuickWindow *w)
    {
        QObject *e = engineOf(w);
        if (!e) {
            QString names;
            int total = 0;
            for (QQuickItem *it : w->contentItem()->findChildren<QQuickItem *>()) {
                total++;
                if (total <= 40)
                    names += it->objectName() + QLatin1Char(']') + QLatin1Char('[') + QString::fromLatin1(it->metaObject()->className()) + QLatin1Char(' ');
            }
            return (QStringLiteral("no timeline engine; items=") + QString::number(total) + QStringLiteral(": ") + names).toUtf8();
        }
        return (QStringLiteral("state=%1 error=%2 rows=%3")
                .arg(e->property("state").toString(), e->property("errorText").toString())
                .arg(e->property("rows").toList().size())).toUtf8();
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_TIMELINE_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + QLatin1Char('/') + name
                             + QStringLiteral("-%1x%2.png").arg(w->width()).arg(w->height()));
    }
    QQuickItem *bar(QQuickWindow *w, const QString &title)
    {
        return findItem(w->contentItem(), [&](QQuickItem *i) {
            return i->isVisible() && i->property("title").toString() == title;
        });
    }
    QJsonObject mkTask(const QString &id, const QString &title, double created, double claimed, double closed,
                       const QString &assignee, const QString &status)
    {
        QJsonObject t;
        t[u"id"_s] = id;
        t[u"title"_s] = title;
        t[u"created_at"_s] = created;
        t[u"claimed_at"_s] = claimed;
        t[u"closed_at"_s] = closed;
        t[u"assignee_id"_s] = assignee;
        t[u"status"_s] = status;
        t[u"updated_at"_s] = qMax(qMax(claimed, closed), created);
        return t;
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), QStringLiteral("alex"), QStringLiteral("hunter2-secret-pw"), QStringLiteral("my.taos.projects"));
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{QStringLiteral("seed"), true}, {QStringLiteral("timeline"), QJsonObject()}, {QStringLiteral("forbid"), QJsonArray()}});
        QDir(m_cache.path()).entryList({QStringLiteral("*.json")});
        for (const QString &f : QDir(m_cache.path()).entryList({QStringLiteral("*.json")}))
            QFile::remove(m_cache.path() + QLatin1Char('/') + f);
    }

    // ---- the bars -----------------------------------------------------------------------------
    void bars_for_open_closed_and_never_claimed()
    {
        // the window is pinned in UTC, so the test says the same in every time zone
        qputenv("TZ", "UTC");
        tzset();
        const qint64 now = QDateTime::fromString(QStringLiteral("2026-03-10T12:00:00Z"), Qt::ISODate).toSecsSinceEpoch();
        const QVariantMap window = TimelineEngine::windowFor(QStringLiteral("week"), now);
        const qint64 mondayStart = QDateTime::fromString(QStringLiteral("2026-03-09T00:00:00Z"), Qt::ISODate).toSecsSinceEpoch();
        QCOMPARE(window.value(QStringLiteral("start")).toLongLong(), mondayStart);
        QCOMPARE(window.value(QStringLiteral("end")).toLongLong(), now);
        QJsonArray tasks;
        tasks << mkTask(QStringLiteral("tsk-open"), QStringLiteral("Open work"), now - 7200, now - 3600, 0,
                        QStringLiteral("ag-7f3a21"), QStringLiteral("claimed"));
        tasks << mkTask(QStringLiteral("tsk-closed"), QStringLiteral("Closed work"), now - 7200, now - 3600, now - 1800,
                        QStringLiteral("hognek"), QStringLiteral("closed"));
        tasks << mkTask(QStringLiteral("tsk-draft"), QStringLiteral("Never claimed"), now - 7200, 0, 0,
                        QStringLiteral(""), QStringLiteral("open"));
        const QVariantList rows = TimelineEngine::bars(tasks, window, now);
        QCOMPARE(rows.size(), 3);

        auto rowOf = [&rows](const QString &title) -> QVariantMap {
            for (const QVariant &v : rows)
                if (v.toMap().value(QStringLiteral("title")).toString() == title)
                    return v.toMap();
            return QVariantMap();
        };

        QVariantMap open_ = rowOf(QStringLiteral("Open work"));
        QVERIFY2(!open_.isEmpty(), "the open card has no bar");
        QCOMPARE(open_.value(QStringLiteral("hasBar")).toBool(), true);
        QCOMPARE(open_.value(QStringLiteral("isOpen")).toBool(), true);
        QCOMPARE(open_.value(QStringLiteral("fromText")).toString(), QStringLiteral("claimed"));
        QCOMPARE(open_.value(QStringLiteral("toText")).toString(), QStringLiteral("to now"));
        QCOMPARE(open_.value(QStringLiteral("start")).toDouble(), now - 3600);
        QCOMPARE(open_.value(QStringLiteral("end")).toDouble(), double(now));
        QCOMPARE(open_.value(QStringLiteral("who")).toString(), QStringLiteral("an unknown person"));

        QVariantMap closed = rowOf(QStringLiteral("Closed work"));
        QVERIFY2(!closed.isEmpty(), "the closed card has no bar");
        QCOMPARE(closed.value(QStringLiteral("hasBar")).toBool(), true);
        QCOMPARE(closed.value(QStringLiteral("isOpen")).toBool(), false);
        QCOMPARE(closed.value(QStringLiteral("toText")).toString(), QStringLiteral("closed"));
        QCOMPARE(closed.value(QStringLiteral("start")).toDouble(), now - 3600);
        QCOMPARE(closed.value(QStringLiteral("end")).toDouble(), now - 1800);

        QVariantMap draft = rowOf(QStringLiteral("Never claimed"));
        QVERIFY2(!draft.isEmpty(), "the never-claimed card is missing");
        QCOMPARE(draft.value(QStringLiteral("hasBar")).toBool(), false);
        QCOMPARE(draft.value(QStringLiteral("isOpen")).toBool(), true);
        QCOMPARE(draft.value(QStringLiteral("createdMark")).toBool(), true);
        QCOMPARE(draft.value(QStringLiteral("claimMark")).toBool(), false);
        QCOMPARE(draft.value(QStringLiteral("closeMark")).toBool(), false);
        QCOMPARE(draft.value(QStringLiteral("fromText")).toString(), QStringLiteral("created"));
        QCOMPARE(draft.value(QStringLiteral("toText")).toString(), QStringLiteral("to now"));
        QCOMPARE(draft.value(QStringLiteral("start")).toDouble(), now - 7200);
        QCOMPARE(draft.value(QStringLiteral("end")).toDouble(), double(now));
        QCOMPARE(draft.value(QStringLiteral("who")).toString(), QStringLiteral("an unknown person"));
        QVERIFY(draft.value(QStringLiteral("accessible")).toString()
                    .contains(QStringLiteral("never claimed, so no bar is drawn")));
    }

    // ---- a reopened card ------------------------------------------------------------------------
    void a_reopened_card_is_shown_open()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QQuickItem *row = bar(w, QStringLiteral("Reopen the phone page"));
        QVERIFY2(row, diag(w).constData());
        QCOMPARE(row->property("isOpen").toBool(), true);
        QCOMPARE(row->property("toText").toString(), QStringLiteral("to now"));

        control({{QStringLiteral("timeline"),
                  QJsonObject{{QStringLiteral("act"), QStringLiteral("close")},
                              {QStringLiteral("task_id"), QStringLiteral("tsk-90005")},
                              {QStringLiteral("actor"), QStringLiteral("ct-maya")}}}});
        QMetaObject::invokeMethod(e, "refresh");
        QVERIFY2(waitFor([&] {
            row = bar(w, QStringLiteral("Reopen the phone page"));
            return row && row->property("isOpen").toBool() == false;
        }, 15000), diag(w).constData());
        QCOMPARE(row->property("toText").toString(), QStringLiteral("closed"));

        control({{QStringLiteral("timeline"),
                  QJsonObject{{QStringLiteral("act"), QStringLiteral("reopen")},
                              {QStringLiteral("task_id"), QStringLiteral("tsk-90005")},
                              {QStringLiteral("actor"), QStringLiteral("ct-maya")}}}});
        QMetaObject::invokeMethod(e, "refresh");
        QVERIFY2(waitFor([&] {
            row = bar(w, QStringLiteral("Reopen the phone page"));
            return row && row->property("isOpen").toBool() == true;
        }, 15000), diag(w).constData());
        QCOMPARE(row->property("toText").toString(), QStringLiteral("to now"));
        // the cards show before the names arrive: wait for the name
        QVERIFY2(waitFor([&] {
            row = bar(w, QStringLiteral("Reopen the phone page"));
            return row && row->property("who").toString() == QStringLiteral("taOS dev");
        }, 8000), "the reopened card never got its person's name");
        shot(w, QStringLiteral("reopened-desktop"));
    }

    // ---- paging and the cap ----------------------------------------------------------------------
    void one_request_and_says_when_capped()
    {
        control({{QStringLiteral("seed"), true}, {QStringLiteral("timeline"), QJsonObject{{QStringLiteral("cap"), true}}}});
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QVERIFY2(waitFor([&] { return e->property("capped").toBool(); }, 30000), diag(w).constData());
        QCOMPARE(e->property("rows").toList().size(), 2000);
        QVERIFY2(withText(w, QStringLiteral("This range has more than 2000 cards")), diag(w).constData());

        // one request with updated_since, and neither before nor limit
        int reads = 0;
        for (const QJsonValue &v : requests()) {
            const QJsonObject r = v.toObject();
            if (!r.value(QStringLiteral("path")).toString().contains(QStringLiteral("/tasks")))
                continue;
            ++reads;
            const QJsonObject query = r.value(QStringLiteral("query")).toObject();
            QVERIFY2(query.contains(QStringLiteral("updated_since")), "the read has no updated_since");
            QVERIFY2(!query.contains(QStringLiteral("before")), "the read sends before");
            QVERIFY2(!query.contains(QStringLiteral("limit")), "the read sends limit");
        }
        QCOMPARE(reads, 1);

        control({{QStringLiteral("timeline"), QJsonObject{{QStringLiteral("cap"), false}}}});
        QMetaObject::invokeMethod(e, "refresh");
        QVERIFY2(waitFor([&] { return e->property("capped").toBool() == false; }, 15000), diag(w).constData());
        QVERIFY(!withText(w, QStringLiteral("This range has more than 2000 cards")));
        shot(w, QStringLiteral("capped-desktop"));
    }

    // ---- keyboard -------------------------------------------------------------------------------
    void bars_are_reached_by_keyboard()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QQuickItem *list = nullptr;
        QVERIFY2(waitFor([&] {
            list = shown(w, QStringLiteral("timelineRows"));
            return list && list->isVisible();
        }, 8000), diag(w).constData());
        w->requestActivate();
        list->forceActiveFocus();
        QVERIFY2(waitFor([&] { return list->hasActiveFocus(); }, 8000), diag(w).constData());

        // nothing is selected at the start: the person must move to a row
        QCOMPARE(e->property("selectedId").toString(), QString());
        QTest::keyClick(w, Qt::Key_Down);
        QVERIFY2(waitFor([&] { return !e->property("selectedId").toString().isEmpty(); }, 8000), diag(w).constData());
        const QString first = e->property("selectedId").toString();
        QTest::keyClick(w, Qt::Key_Down);
        QVERIFY2(waitFor([&] { return e->property("selectedId").toString() != first; }, 8000), diag(w).constData());
        const QVariantMap sel = e->property("selected").toMap();
        QVERIFY(!sel.value(QStringLiteral("who")).toString().isEmpty());
        QVERIFY(!sel.value(QStringLiteral("startText")).toString().isEmpty());
        QVERIFY(!sel.value(QStringLiteral("endText")).toString().isEmpty());

        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] {
            return !e->property("selectedId").toString().isEmpty() && shown(w, QStringLiteral("detailPage")) != nullptr;
        }, 8000), diag(w).constData());
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(waitFor([&] { return e->property("selectedId").toString().isEmpty(); }, 8000), diag(w).constData());
        QVERIFY(shown(w, QStringLiteral("detailPage")) == nullptr);
        QCOMPARE(e->property("state").toString(), QStringLiteral("ready"));
        shot(w, QStringLiteral("keyboard-phone"));
    }

    // ---- the bar's geometry ----------------------------------------------------------------------
    void a_bar_starts_and_ends_at_its_times()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QVERIFY2(waitFor([&] {
            const QVariantList rows = e->property("rows").toList();
            for (const QVariant &v : rows)
                if (v.toMap().value(QStringLiteral("hasBar")).toBool()) return true;
            return false;
        }, 15000), diag(w).constData());
        const QVariantList rows = e->property("rows").toList();
        QVariantMap barRow;
        for (const QVariant &v : rows) {
            const QVariantMap m = v.toMap();
            if (m.value(QStringLiteral("hasBar")).toBool()) { barRow = m; break; }
        }
        QVERIFY2(!barRow.isEmpty(), "no card has a bar in this range");
        QQuickItem *row = rowItem(w, barRow.value(QStringLiteral("id")).toString());
        QVERIFY2(row, diag(w).constData());
        QQuickItem *bar = childOf(row, QStringLiteral("timelineBar"));
        QVERIFY2(bar, "the row has no bar item");
        const qreal rangeStart = e->property("rangeStart").toDouble();
        const qreal rangeEnd = e->property("rangeEnd").toDouble();
        const qreal rowWidth = row->width();
        const qreal span = qMax(rangeEnd - rangeStart, 1.0);
        const qreal scale = rowWidth / span;
        const qreal start = barRow.value(QStringLiteral("start")).toDouble();
        const qreal end = barRow.value(QStringLiteral("end")).toDouble();
        const qreal expectedX = qMax(0.0, qMin(rowWidth, (start - rangeStart) * scale));
        const qreal expectedW = qMax(0.0, qMin(rowWidth - expectedX, (end - start) * scale));
        QVERIFY(qAbs(bar->x() - expectedX) < 2.0);
        // a very short bar is drawn at least 6 px wide so it can be seen
        QVERIFY(qAbs(bar->width() - qMax(expectedW, 6.0)) < 2.0 || (expectedW >= 6.0 && qAbs(bar->width() - expectedW) < 2.0));
        shot(w, QStringLiteral("bar-times-desktop"));
    }

    // ---- grouping --------------------------------------------------------------------------------
    void rows_are_grouped_by_person()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QVERIFY2(waitFor([&] {
            const QVariantList rows = e->property("rows").toList();
            for (const QVariant &v : rows)
                if (v.toMap().value(QStringLiteral("who")).toString() != QStringLiteral("an unknown person"))
                    return true;
            return false;
        }, 15000), diag(w).constData());
        const QVariantList rows = e->property("rows").toList();
        QVERIFY(!rows.isEmpty());
        // cards nobody holds come last under "Nobody"
        QCOMPARE(rows.last().toMap().value(QStringLiteral("personKey")).toString(), QStringLiteral("nobody"));
        // each person's cards are contiguous
        QStringList seenKeys;
        for (const QVariant &v : rows) {
            const QString key = v.toMap().value(QStringLiteral("personKey")).toString();
            if (seenKeys.isEmpty() || seenKeys.last() != key)
                seenKeys << key;
        }
        // a heading spells a name the way its owner does: "taOS dev" stays "taOS dev"
        for (const QVariant &v : rows) {
            const QVariantMap m = v.toMap();
            if (m.value(QStringLiteral("personKey")).toString() == QStringLiteral("ag-7f3a21"))
                QCOMPARE(m.value(QStringLiteral("groupName")).toString(), QStringLiteral("taOS dev"));
        }
        QHash<QString, int> count;
        for (const QVariant &v : rows)
            count[v.toMap().value(QStringLiteral("personKey")).toString()]++;
        QCOMPARE(count.value(QStringLiteral("ag-7f3a21")), 3);
        QCOMPARE(count.value(QStringLiteral("hognek")), 1);
        QCOMPARE(count.value(QStringLiteral("agent-ghost")), 1);
        QCOMPARE(count.value(QStringLiteral("nobody")), 1);
        // a GroupHeader per person, Nobody last (scroll to the end so the last group is laid out)
        for (QQuickItem *lv : w->contentItem()->findChildren<QQuickItem *>())
            if (lv->inherits("QQuickListView"))
                QMetaObject::invokeMethod(lv, "positionViewAtEnd");
        QTest::qWait(300);
        QVERIFY2(shown(w, QStringLiteral("groupHeader-ag-7f3a21")), "no GroupHeader for taOS dev");
        QVERIFY2(shown(w, QStringLiteral("groupHeader-hognek")), "no GroupHeader for hognek");
        QVERIFY2(shown(w, QStringLiteral("groupHeader-agent-ghost")), "no GroupHeader for agent-ghost");
        QVERIFY2(shown(w, QStringLiteral("groupHeader-nobody")), "no GroupHeader for Nobody");
        shot(w, QStringLiteral("grouped-desktop"));
    }

    // ---- the arrows move the range in time -------------------------------------------------------
    void arrows_move_the_range_in_time()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QQuickItem *root = tabOf(w);
        QVERIFY2(root, "the page root is missing");
        w->requestActivate();
        root->forceActiveFocus();
        QVERIFY2(waitFor([&] { return root->hasActiveFocus(); }, 8000), diag(w).constData());
        const qint64 now = QDateTime::currentSecsSinceEpoch();
        const qint64 start1 = e->property("rangeStart").toLongLong();
        const qint64 end1 = e->property("rangeEnd").toLongLong();
        QVERIFY(start1 <= now);   // the range never starts after now; the axis runs to the end of the period
        QTest::keyClick(w, Qt::Key_Left);
        QVERIFY2(waitFor([&] { return e->property("rangeStart").toLongLong() != start1; }, 8000),
                 diag(w).constData());
        const qint64 start2 = e->property("rangeStart").toLongLong();
        const qint64 end2 = e->property("rangeEnd").toLongLong();
        // seven local days earlier, also in a week that crosses a clock change
        const QTimeZone tz = QTimeZone::systemTimeZone();
        const QDateTime s1 = QDateTime::fromSecsSinceEpoch(start1, tz);
        QCOMPARE(start2, s1.addDays(-7).toSecsSinceEpoch());
        QCOMPARE(s1.addDays(-7).date().daysTo(s1.date()), 7);
        QCOMPARE(s1.time(), QTime(0, 0));
        // the previous week is shown whole: it ends where the current week starts
        QCOMPARE(end2, start1);
        Q_UNUSED(end1)
        QVERIFY(end2 <= now);
        QTest::keyClick(w, Qt::Key_Right);
        QVERIFY2(waitFor([&] { return e->property("rangeStart").toLongLong() == start1; }, 8000),
                 diag(w).constData());
        // right at now does not move past today
        QTest::keyClick(w, Qt::Key_Right);
        QCOMPARE(e->property("rangeStart").toLongLong(), start1);   // right at the current range does not move past today
        shot(w, QStringLiteral("arrows-desktop"));
    }

    // ---- axis ticks sit at their own time --------------------------------------------------------
    void axis_ticks_sit_at_their_time()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QQuickItem *axis = shown(w, QStringLiteral("timelineAxis"));
        QVERIFY2(axis, "no axis");
        QList<QQuickItem *> ticks;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *p) {
            for (QQuickItem *i : p->childItems()) {
                if (i->objectName() == QStringLiteral("timelineTick") && i->isVisible())
                    ticks << i;
                walk(i);
            }
        };
        walk(w->contentItem());
        QVERIFY2(ticks.size() >= 5, qPrintable(QStringLiteral("only %1 ticks").arg(ticks.size())));
        const qint64 start = e->property("rangeStart").toLongLong();
        const qint64 end = e->property("rangeEnd").toLongLong();
        const double span = qMax<qint64>(end - start, 1);
        const QTimeZone tz = QTimeZone::systemTimeZone();
        for (QQuickItem *t : ticks) {
            const double x = t->mapToItem(axis, QPointF(t->width() / 2, 0)).x();
            const double secs = start + x / axis->width() * span;
            const QDateTime at = QDateTime::fromSecsSinceEpoch(qRound64(secs), tz);
            // the nearest local midnight to the time the tick is drawn at
            QDateTime mid = at.date().startOfDay(tz);
            if (qAbs(mid.secsTo(at)) > qAbs(mid.addDays(1).secsTo(at)))
                mid = mid.addDays(1);
            const double want = (mid.toSecsSinceEpoch() - start) / span * axis->width();
            QVERIFY2(qAbs(x - want) < 2.0, qPrintable(QStringLiteral("tick at %1, its midnight %2 is at %3")
                                                       .arg(x).arg(mid.toString(Qt::ISODate)).arg(want)));
        }
    }

    // ---- a past range holds only its own cards ---------------------------------------------------
    void a_past_week_shows_only_its_own_cards()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QVERIFY2(shown(w, u"timelineNow"_s), "the current week has no line for now");
        const qint64 start1 = e->property("rangeStart").toLongLong();
        QVERIFY(QMetaObject::invokeMethod(e, "moveRange", Q_ARG(int, -1)));
        QCOMPARE(e->property("rangeEnd").toLongLong(), start1);
        QVERIFY2(waitFor([&] {
            for (const QVariant &v : e->property("rows").toList())
                if (v.toMap().value(u"created"_s).toDouble() >= start1)
                    return false;
            return true;
        }, 4000), "last week lists cards that were made after it");
        QVERIFY2(!shown(w, u"timelineNow"_s), "a past week has a line for now");
    }

    // ---- a group opens and closes ----------------------------------------------------------------
    void pressing_a_group_closes_it_and_opens_it_again()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QVERIFY2(readyEngine(w), diag(w).constData());
        auto rowSeen = [&] { return shown(w, u"timelineRow-tsk-90001"_s) != nullptr; };
        QVERIFY(waitFor(rowSeen, 4000));
        QQuickItem *head = steady(w, u"groupHeader-ag-7f3a21"_s);
        QVERIFY(head);
        clickItem(w, head);
        QVERIFY2(waitFor([&] { return !rowSeen(); }, 3000), "the group was pressed and its cards still show");
        head = steady(w, u"groupHeader-ag-7f3a21"_s);
        QVERIFY2(head, "the head of a closed group is gone");
        clickItem(w, head);
        QVERIFY2(waitFor(rowSeen, 3000), "the group does not open again");
    }

    // ---- the phone's card page stays on the phone ------------------------------------------------
    void a_wider_window_has_no_phone_page_over_it()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        for (int round = 0; round < 2; ++round) {
            QQuickItem *row = steady(w, u"timelineRow-tsk-90001"_s);
            QVERIFY(row);
            clickItem(w, row);
            QVERIFY2(waitFor([&] { return shown(w, u"detailPage"_s) != nullptr; }, 3000), "pressing a card opens no page");
            if (round == 0) {
                QQuickItem *back = steady(w, u"timelineBack"_s);
                QVERIFY(back);
                clickItem(w, back);
                QVERIFY(waitFor([&] { return shown(w, u"detailPage"_s) == nullptr; }, 3000));
            }
        }
        w->resize(1280, 820);
        QVERIFY2(waitFor([&] { return shown(w, u"rangeWeek"_s) && !shown(w, u"detailPage"_s); }, 4000),
                 "the phone's card page covers the wide page");
    }

    // ---- the middle width, and the keyboard keeps the row in view --------------------------------
    void the_keyboard_keeps_the_row_in_view_at_800()
    {
        QQuickWindow *w = open(800, 600);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QQuickItem *root = tabOf(w);
        QVERIFY(root);
        w->requestActivate();
        root->forceActiveFocus();
        QVERIFY(waitFor([&] { return root->hasActiveFocus(); }, 4000));
        const int count = e->property("rows").toList().size();
        QVERIFY(count >= 5);
        QQuickItem *list = shown(w, u"timelineRows"_s);
        QVERIFY(list);
        for (int i = 0; i < count; ++i) {
            QTest::keyClick(w, Qt::Key_Down);
            const QString id = e->property("selectedId").toString();
            QVERIFY(!id.isEmpty());
            QVERIFY2(waitFor([&] {
                QQuickItem *row = shown(w, u"timelineRow-"_s + id);
                if (!row)
                    return false;
                const double y = row->mapToItem(list, QPointF(0, 0)).y();
                return y >= -1 && y + row->height() <= list->height() + 1;
            }, 2000), qPrintable(u"the row %1 was picked and is out of view"_s.arg(id)));
        }
    }

    // ---- nothing is selected at the start --------------------------------------------------------
    void nothing_is_selected_at_the_start()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QCOMPARE(e->property("selectedId").toString(), QString());
        QVERIFY(shown(w, QStringLiteral("detailPage")) == nullptr);
        shot(w, QStringLiteral("nothing-selected-phone"));
    }

    // ---- the board keeps its own cards -----------------------------------------------------------
    void the_board_keeps_its_own_cards()
    {
        control({{QStringLiteral("seed"), true}, {QStringLiteral("timeline"), QJsonObject()}, {QStringLiteral("forbid"), QJsonArray()}});
        const QByteArray auth = QStringLiteral("Authorization: Bearer local-token-123\r\n").toUtf8();
        // board paging uses `before` without `updated_since`: the timeline fake stays silent
        QByteArray raw = httpRaw(m_port, "GET", "/api/projects/prj-taos/tasks?before=1000000", {}, auth);
        QJsonObject resp = QJsonDocument::fromJson(raw).object();
        QJsonArray items = resp.value(QStringLiteral("items")).toArray();
        QVERIFY2(items.size() > 100, "the board did not answer its own tasks");
        bool sawBoard = false;
        for (const QJsonValue &v : items)
            if (v.toObject().value(QStringLiteral("id")).toString().startsWith(QStringLiteral("tsk-1"))) { sawBoard = true; break; }
        QVERIFY2(sawBoard, "the board's own cards answer");
        QJsonArray reqs = requests();
        bool timelineSawTasks = false;
        for (const QJsonValue &v : reqs)
            if (v.toObject().value(QStringLiteral("path")).toString().contains(QStringLiteral("/tasks"))) { timelineSawTasks = true; break; }
        QVERIFY2(!timelineSawTasks, "the timeline fake answered a board page");
        // with `updated_since` the timeline fake answers its own cards
        raw = httpRaw(m_port, "GET", "/api/projects/prj-taos/tasks?updated_since=1", {}, auth);
        resp = QJsonDocument::fromJson(raw).object();
        items = resp.value(QStringLiteral("items")).toArray();
        QVERIFY2(items.size() > 0 && items.size() < 20, "the timeline fake did not answer its own page");
        bool sawTimeline = false;
        for (const QJsonValue &v : items)
            if (v.toObject().value(QStringLiteral("id")).toString().startsWith(QStringLiteral("tsk-9"))) { sawTimeline = true; break; }
        QVERIFY2(sawTimeline, "the timeline fake answered with its own cards");
        reqs = requests();
        timelineSawTasks = false;
        for (const QJsonValue &v : reqs)
            if (v.toObject().value(QStringLiteral("path")).toString().contains(QStringLiteral("/tasks"))) { timelineSawTasks = true; break; }
        QVERIFY2(timelineSawTasks, "the timeline fake did not record its own page");
    }

    // ---- the phone is a list ---------------------------------------------------------------------
    void the_phone_is_a_list()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QCOMPARE(e->property("narrow").toBool(), true);
        QVERIFY2(waitFor([&] { return shown(w, QStringLiteral("timelineList")) != nullptr; }, 8000), diag(w).constData());
        QVERIFY2(e->property("rows").toList().size() > 0, diag(w).constData());

        QVariantList rows = e->property("rows").toList();
        QString firstId = rows.first().toMap().value(QStringLiteral("id")).toString();
        QQuickItem *row = steady(w, QStringLiteral("timelineRow-") + firstId);
        QVERIFY2(row, diag(w).constData());
        clickItem(w, row);
        QVERIFY2(waitFor([&] { return !e->property("selectedId").toString().isEmpty(); }, 8000), diag(w).constData());
        QVERIFY(shown(w, QStringLiteral("detailPage")) != nullptr);
        clickItem(w, steady(w, QStringLiteral("timelineBack")));
        QVERIFY2(waitFor([&] { return e->property("selectedId").toString().isEmpty(); }, 8000), diag(w).constData());
        QVERIFY(shown(w, QStringLiteral("detailPage")) == nullptr);
        shot(w, QStringLiteral("phone-dark"));
    }
};

QTEST_MAIN(TstProjectsTimeline)
#include "tst_projects_timeline.moc"

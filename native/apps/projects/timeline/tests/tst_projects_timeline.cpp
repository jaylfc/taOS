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
#include <QMetaObject>
#include <QPoint>
#include <QPointF>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTcpSocket>
#include <QTest>
#include <QTemporaryDir>
#include <QVariant>
#include <QVariantList>
#include <QVariantMap>

#include "apphost.h"
#include "timelineengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(QStringLiteral("127.0.0.1"), port);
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
        QObject *engine = w->findChild<QObject *>(QStringLiteral("engine"));
        if (!engine || !waitFor([&] { return engine->property("state").toString() == QStringLiteral("ready")
                                          && engine->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        g_currentContext->announceActivation({QStringLiteral("--project"), QStringLiteral("prj-taos"), QStringLiteral("--tab"), tab});
        QObject *reg = w->findChild<QObject *>(QStringLiteral("tabRegistry"), Qt::FindChildrenRecursively);
        if (reg && !waitFor([&] { return reg->property("currentId").toString() == tab; }, 8000))
            return nullptr;
        return w;
    }
    QObject *engineOf(QQuickWindow *w) { return w->findChild<QObject *>(QStringLiteral("timelineEngine")); }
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
        if (!e)
            return QByteArrayLiteral("no timeline engine");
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
        QCOMPARE(row->property("who").toString(), QStringLiteral("taOS dev"));
        shot(w, QStringLiteral("reopened-desktop"));
    }

    // ---- paging and the cap ----------------------------------------------------------------------
    void pages_back_and_says_when_capped()
    {
        control({{QStringLiteral("seed"), true}, {QStringLiteral("timeline"), QJsonObject{{QStringLiteral("cap"), true}}}});
        QQuickWindow *w = open(1280, 820);
        QVERIFY2(w, "the page did not open");
        QObject *e = readyEngine(w);
        QVERIFY2(e, diag(w).constData());
        QVERIFY2(waitFor([&] { return e->property("capped").toBool(); }, 30000), diag(w).constData());
        QCOMPARE(e->property("pages").toInt(), 20);
        QVERIFY2(withText(w, QStringLiteral("More cards may be in this range")), diag(w).constData());

        bool sawBefore = false;
        for (const QJsonValue &v : requests()) {
            const QJsonObject r = v.toObject();
            if (r.value(QStringLiteral("path")).toString().contains(QStringLiteral("/tasks"))) {
                const QJsonObject query = r.value(QStringLiteral("query")).toObject();
                if (query.contains(QStringLiteral("before"))) {
                    sawBefore = true;
                    break;
                }
            }
        }
        QVERIFY2(sawBefore, "the page never paged back with before");

        control({{QStringLiteral("timeline"), QJsonObject{{QStringLiteral("cap"), false}}}});
        QMetaObject::invokeMethod(e, "refresh");
        QVERIFY2(waitFor([&] { return e->property("capped").toBool() == false; }, 15000), diag(w).constData());
        QVERIFY(!withText(w, QStringLiteral("More cards may be in this range")));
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

        QVERIFY2(waitFor([&] { return !e->property("selectedId").toString().isEmpty(); }, 8000), diag(w).constData());
        const QString first = e->property("selectedId").toString();
        QTest::keyClick(w, Qt::Key_Down);
        QVERIFY2(waitFor([&] { return e->property("selectedId").toString() != first; }, 8000), diag(w).constData());
        const QVariantMap sel = e->property("selected").toMap();
        QVERIFY(!sel.value(QStringLiteral("who")).toString().isEmpty());
        QVERIFY(!sel.value(QStringLiteral("fromText")).toString().isEmpty());
        QVERIFY(!sel.value(QStringLiteral("toText")).toString().isEmpty());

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

// SPDX-License-Identifier: AGPL-3.0-or-later
// Reorder, drag, phone move/filter, QSettings persistence, pending rows, hidden middle neighbour,
// list-switch safety, and queued rapid moves for the Lists tab (NP-12b).
#include <QDir>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuickItem>
#include <QQuickWindow>
#include <QStyleHints>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QtTest>
#include <algorithm>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
QStringList g_warnings;
QtMessageHandler g_prevHandler = nullptr;
void orderHandler(QtMsgType t, const QMessageLogContext &c, const QString &m)
{
    if (m.contains(u"Unable to assign [undefined]"_s) || m.contains(u"no glyph named"_s)
        || ((t == QtWarningMsg || t == QtCriticalMsg) && (m.contains(u"lists/"_s) || m.contains(u"ListsTab"_s)
                                                         || m.contains(u"EntryRow"_s) || m.contains(u"EntriesView"_s))))
        g_warnings << m;
    if (g_prevHandler)
        g_prevHandler(t, c, m);
}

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

QQuickItem *pageOf(QQuickWindow *w)
{
    return findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"listsTab"_s; });
}

QObject *objNamed(QQuickWindow *w, const QString &name)
{
    QQuickItem *t = pageOf(w);
    if (!t)
        return nullptr;
    return t->objectName() == name ? t : t->findChild<QObject *>(name, Qt::FindChildrenRecursively);
}

QList<QQuickItem *> allItems(QQuickWindow *w)
{
    QList<QQuickItem *> out = findItems(w->contentItem(), [](QQuickItem *) { return true; });
    for (QQuickItem *c : w->findChildren<QQuickItem *>())
        out.append(c);
    return out;
}

QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    for (QQuickItem *i : allItems(w))
        if (i->objectName() == name && i->isVisible() && i->width() > 0 && i->height() > 0)
            return i;
    return nullptr;
}

QList<QQuickItem *> shownPrefix(QQuickWindow *w, const QString &prefix)
{
    QList<QQuickItem *> rows;
    for (QQuickItem *i : allItems(w))
        if (i->objectName().startsWith(prefix) && i->isVisible() && i->height() > 0 && i->width() > 0)
            rows.append(i);
    std::sort(rows.begin(), rows.end(), [](QQuickItem *a, QQuickItem *b) {
        return a->mapToScene({0, 0}).y() < b->mapToScene({0, 0}).y();
    });
    return rows;
}

QStringList shownIds(QQuickWindow *w, const QString &prefix)
{
    QStringList out;
    for (QQuickItem *r : shownPrefix(w, prefix))
        out << r->objectName().mid(prefix.size());
    return out;
}

    QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
// Clicks an item once it has stopped moving: a page or sheet that slides in shows its buttons before they are in place.
// Taking a picture first runs the layout that is still waiting for a frame.
void clickItem(QQuickWindow *w, QQuickItem *i)
{
    const QString name = i->objectName();
    QPoint last(-1, -1);
    const bool still = waitFor([&] {
        w->grabWindow();
        i = shown(w, name);
        const QPoint now = i ? centre(i) : QPoint(-1, -1);
        const bool same = i && now == last;
        last = now;
        QTest::qWait(60);
        return same;
    }, 5000);
    QVERIFY2(still, qPrintable(name + u" did not come to rest"_s));
    QTest::mouseClick(w, Qt::LeftButton, {}, last);
}
bool pick(QQuickWindow *w, const QString &id)
{
    QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
    return reg && QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, id));
}
QString focusedName(QQuickWindow *w)
{
    QQuickItem *f = w->activeFocusItem();
    while (f) {
        if (!f->objectName().isEmpty())
            return f->objectName();
        f = f->parentItem();
    }
    return {};
}

QStringList pastRightEdge(QQuickWindow *w)
{
    QStringList out;
    QQuickItem *page = pageOf(w);
    if (!page)
        return {u"no page"_s};
    for (QQuickItem *i : findItems(page, [](QQuickItem *) { return true; })) {
        if (!i->isVisible() || i->width() <= 0 || i->height() <= 0
            || QByteArray(i->metaObject()->className()).startsWith("TouchTarget"))
            continue;
        const QRectF r = i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
        if (r.right() > w->width() + 1)
            out << u"%1 right %2"_s.arg(i->objectName().isEmpty() ? QString::fromLatin1(i->metaObject()->className()) : i->objectName()).arg(r.right());
    }
    return out;
}
} // namespace

class TstProjectsListsOrder : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    void control(const QJsonObject &body)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(body).toJson(QJsonDocument::Compact));
    }
    void listsControl(const QJsonObject &listsBody) { control({{u"lists"_s, listsBody}}); }

    QJsonArray listReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"list_reqs"_s).toArray();
    }

    QJsonArray postBodies(const QString &pathPart)
    {
        QJsonArray out;
        for (const QJsonValue &v : listReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == u"POST"_s && o.value(u"path"_s).toString().contains(pathPart))
                out.append(o.value(u"body"_s));
        }
        return out;
    }

    QStringList bodyIds(const QJsonValue &body)
    {
        QStringList out;
        for (const QJsonValue &v : body.toObject().value(u"entries"_s).toArray())
            out << v.toObject().value(u"id"_s).toString();
        return out;
    }

    QStringList engineOrder(QQuickWindow *w)
    {
        QStringList out;
        QObject *eng = objNamed(w, u"listsEngine"_s);
        if (!eng)
            return out;
        for (const QVariant &v : eng->property("entries").toList())
            out << v.toMap().value(u"id"_s).toString();
        return out;
    }

    void addList(const QString &title) { listsControl({{u"add_lists"_s, QJsonArray{QJsonObject{{u"title"_s, title}}}}}); }
    void addEntry(const QString &list, const QString &text, bool done = false, const QString &status = u"new"_s)
    {
        listsControl({{u"add_entries"_s, QJsonArray{QJsonObject{
            {u"list"_s, list}, {u"text"_s, text}, {u"done"_s, done}, {u"status"_s, status},
        }}}});
    }

    QQuickWindow *openReady(int width = 1280, int height = 800)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        if (!waitFor([&] { QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s); return reg && reg->property("ids").toStringList().contains(u"lists"_s); }, 8000))
            return nullptr;
        pick(w, u"lists"_s);
        if (!waitFor([&] { auto *p = pageOf(w); return p && p->isVisible() && objNamed(w, u"listsEngine"_s); }, 8000))
            return nullptr;
        QObject *eng = objNamed(w, u"listsEngine"_s);
        if (!eng || !waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000))
            return nullptr;
        return w;
    }

    bool entriesReady(QQuickWindow *w)
    {
        return waitFor([&] {
            QObject *e = objNamed(w, u"listsEngine"_s);
            return e && e->property("entriesState").toString() == u"ready"_s;
        }, 8000);
    }

private Q_SLOTS:
    void initTestCase()
    {
        g_prevHandler = qInstallMessageHandler(orderHandler);
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        qInstallMessageHandler(g_prevHandler);
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{u"seed"_s, true}});
        listsControl({{u"seed"_s, true}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
        g_warnings.clear();
    }
    void cleanup()
    {
        m_host->unload();
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n')));
    }

    // 1. Dragging a row sends one reorder body for the whole list.
    void dragging_sends_one_body()
    {
        addList(u"Queue"_s);
        addEntry(u"Queue"_s, u"First"_s);
        addEntry(u"Queue"_s, u"Second"_s);
        addEntry(u"Queue"_s, u"Third"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        QQuickItem *handle = shown(w, u"dragHandle-ent-0001"_s);
        QQuickItem *targetRow = shown(w, u"entryRow-ent-0003"_s);
        QVERIFY2(handle, "no drag handle on entry row");
        QVERIFY(targetRow);
        const QPoint from = centre(handle);
        const QPoint to(from.x(), targetRow->mapToScene(QPointF(0, targetRow->height() - 4)).toPoint().y());

        QTest::mousePress(w, Qt::LeftButton, {}, from);
        QTest::qWait(40);
        QTest::mouseMove(w, QPoint(from.x(), (from.y() + to.y()) / 2));
        QTest::qWait(40);
        QTest::mouseMove(w, to);
        QTest::qWait(40);
        QTest::mouseRelease(w, Qt::LeftButton, {}, to);

        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000),
                 "dragging did not send a single reorder request");
        QCOMPARE(bodyIds(postBodies(u"/entries/reorder"_s).first()),
                 (QStringList{u"ent-0002"_s, u"ent-0003"_s, u"ent-0001"_s}));
    }

    // 2. Move down from the Move menu on a phone (390x844).
    void move_down_from_menu_on_phone()
    {
        addList(u"Phone"_s);
        addEntry(u"Phone"_s, u"Alpha"_s);
        addEntry(u"Phone"_s, u"Beta"_s);
        QQuickWindow *w = openReady(390, 844);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(w, u"listRow-lst-0001"_s) != nullptr; }, 8000));
        clickItem(w, shown(w, u"listRow-lst-0001"_s));
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shown(w, u"moveEntryButton-ent-0001"_s) != nullptr; }, 8000));
        QVERIFY2(pastRightEdge(w).isEmpty(), qPrintable(pastRightEdge(w).join(u", "_s)));

        clickItem(w, shown(w, u"moveEntryButton-ent-0001"_s));
        QVERIFY2(waitFor([&] { return shown(w, u"moveItem-ent-0001-down"_s) != nullptr; }, 5000),
                 "Move down item did not open on phone");
        clickItem(w, shown(w, u"moveItem-ent-0001-down"_s));
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000),
                 "Move down did not send reorder");
        QCOMPARE(bodyIds(postBodies(u"/entries/reorder"_s).first()), (QStringList{u"ent-0002"_s, u"ent-0001"_s}));
    }

    // 3. Status filter and Hide done are present and usable on a phone, and filterNote updates live.
    void filter_is_present_on_phone()
    {
        addList(u"Phone"_s);
        addEntry(u"Phone"_s, u"Open one"_s, false, u"new"_s);
        addEntry(u"Phone"_s, u"Done one"_s, true, u"seen"_s);
        QQuickWindow *w = openReady(390, 844);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(w, u"listRow-lst-0001"_s) != nullptr; }, 8000));
        clickItem(w, shown(w, u"listRow-lst-0001"_s));
        QVERIFY(entriesReady(w));
        QVERIFY2(waitFor([&] { return shown(w, u"statusFilterCombo"_s) != nullptr && shown(w, u"hideDoneCheck"_s) != nullptr; }, 8000),
                 "filter controls missing on phone");
        QVERIFY2(pastRightEdge(w).isEmpty(), qPrintable(pastRightEdge(w).join(u", "_s)));

        clickItem(w, shown(w, u"hideDoneCheck"_s));
        QVERIFY2(waitFor([&] { return shownIds(w, u"entryRow-"_s) == QStringList{u"ent-0001"_s}; }, 8000),
                 "Hide done did not hide done row on phone");
        QVERIFY2(waitFor([&] {
            QQuickItem *n = shown(w, u"listsFilterNote"_s);
            return n && n->property("text").toString().contains(u"1 hidden"_s);
        }, 5000), "filterNote did not show 1 hidden");

        // Ticking the remaining open row updates filterNote to "2 hidden" without a filter change
        clickItem(w, shown(w, u"entryDone-ent-0001"_s));
        QVERIFY2(waitFor([&] {
            QQuickItem *n = shown(w, u"listsFilterNote"_s);
            return n && n->property("text").toString().contains(u"2 hidden"_s);
        }, 8000), "filterNote stayed stale after ticking a row");
    }

    // 4. Filter persists in QSettings across a brand-new engine / app launch.
    void filter_persists_in_new_engine()
    {
        addList(u"Queue"_s);
        addEntry(u"Queue"_s, u"A"_s, false, u"new"_s);
        addEntry(u"Queue"_s, u"B"_s, true, u"seen"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QMetaObject::invokeMethod(eng, "setFilterStatus", Q_ARG(QString, u"seen"_s));
        QMetaObject::invokeMethod(eng, "setHideDone", Q_ARG(bool, true));
        QCOMPARE(eng->property("filterStatus").toString(), u"seen"_s);
        QCOMPARE(eng->property("hideDone").toBool(), true);

        m_host->unload();

        QQuickWindow *w2 = openReady();
        QVERIFY(w2 && entriesReady(w2));
        QObject *eng2 = objNamed(w2, u"listsEngine"_s);
        QCOMPARE(eng2->property("filterStatus").toString(), u"seen"_s);
        QCOMPARE(eng2->property("hideDone").toBool(), true);
    }

    // 5. Pending add shows even with a filter on, and its temp id is excluded from reorder body.
    void pending_add_shows_with_filter_and_excluded_from_reorder()
    {
        addList(u"Queue"_s);
        addEntry(u"Queue"_s, u"Seen A"_s, false, u"seen"_s);
        addEntry(u"Queue"_s, u"Seen B"_s, false, u"seen"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QMetaObject::invokeMethod(eng, "setFilterStatus", Q_ARG(QString, u"seen"_s));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 8000));

        listsControl({{u"hold_write_ms"_s, 700}});
        QMetaObject::invokeMethod(eng, "addEntry", Q_ARG(QString, u"Brand new pending"_s));
        QVERIFY2(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 3000),
                 "pending quick add hidden by status filter");

        // Trigger a reorder while the pending row is still in flight: temp id must NOT be in the body
        QMetaObject::invokeMethod(eng, "moveEntry", Q_ARG(QString, u"ent-0001"_s), Q_ARG(bool, false));
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000),
                 "no reorder sent while pending row exists");
        const QStringList ids = bodyIds(postBodies(u"/entries/reorder"_s).first());
        QCOMPARE(ids, (QStringList{u"ent-0002"_s, u"ent-0001"_s}));
    }

    // 6. Move jumps a hidden neighbour in the MIDDLE and leaves it at index 1.
    void move_jumps_hidden_middle_neighbour()
    {
        addList(u"Queue"_s);
        addEntry(u"Queue"_s, u"Open Top"_s, false);
        addEntry(u"Queue"_s, u"Done Middle"_s, true);
        addEntry(u"Queue"_s, u"Open Bottom"_s, false);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QMetaObject::invokeMethod(objNamed(w, u"listsEngine"_s), "setHideDone", Q_ARG(bool, true));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s) == (QStringList{u"ent-0001"_s, u"ent-0003"_s}); }, 8000));

        QQuickItem *top = shown(w, u"entryRow-ent-0001"_s);
        top->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down, Qt::AltModifier);
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000), "no reorder sent");
        QCOMPARE(bodyIds(postBodies(u"/entries/reorder"_s).first()),
                 (QStringList{u"ent-0003"_s, u"ent-0002"_s, u"ent-0001"_s}));
        QCOMPARE(shownIds(w, u"entryRow-"_s), (QStringList{u"ent-0003"_s, u"ent-0001"_s}));
    }

    // 7. Changing list before reorder answer arrives leaves the new list untouched.
    void changing_list_before_answer_leaves_new_list_alone()
    {
        addList(u"First"_s);
        addList(u"Second"_s);
        addEntry(u"First"_s, u"F1"_s);
        addEntry(u"First"_s, u"F2"_s);
        addEntry(u"Second"_s, u"S1"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 8000));

        listsControl({{u"hold_write_ms"_s, 500}});
        QMetaObject::invokeMethod(objNamed(w, u"listsEngine"_s), "moveEntry", Q_ARG(QString, u"ent-0001"_s), Q_ARG(bool, false));
        QMetaObject::invokeMethod(objNamed(w, u"listsEngine"_s), "selectList", Q_ARG(QString, u"lst-0002"_s));
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return engineOrder(w) == QStringList{u"ent-0003"_s}; }, 8000));
        QTest::qWait(700); // wait for lst-0001 reorder answer to arrive
        QCOMPARE(engineOrder(w), QStringList{u"ent-0003"_s});
    }

    // 8. Two quick Alt+Down moves keep focus on the moved row, serialize requests, and both hold.
    void two_quick_moves_both_hold_and_keep_focus()
    {
        addList(u"Queue"_s);
        addEntry(u"Queue"_s, u"One"_s);
        addEntry(u"Queue"_s, u"Two"_s);
        addEntry(u"Queue"_s, u"Three"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        listsControl({{u"hold_write_ms"_s, 300}});
        QQuickItem *row = shown(w, u"entryRow-ent-0001"_s);
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down, Qt::AltModifier);
        QVERIFY(waitFor([&] { return focusedName(w) == u"entryRow-ent-0001"_s; }, 3000));
        QTest::keyClick(w, Qt::Key_Down, Qt::AltModifier);
        QVERIFY(waitFor([&] { return focusedName(w) == u"entryRow-ent-0001"_s; }, 3000));

        // Optimistic order already reflects both moves
        QCOMPARE(engineOrder(w), (QStringList{u"ent-0002"_s, u"ent-0003"_s, u"ent-0001"_s}));
        // Serialized requests finish with the final order [2, 3, 1]
        QVERIFY2(waitFor([&] {
            const QJsonArray bodies = postBodies(u"/entries/reorder"_s);
            return bodies.size() >= 2 && bodyIds(bodies.last()) == (QStringList{u"ent-0002"_s, u"ent-0003"_s, u"ent-0001"_s});
        }, 8000), "second rapid move was lost");
        QCOMPARE(engineOrder(w), (QStringList{u"ent-0002"_s, u"ent-0003"_s, u"ent-0001"_s}));
    }

    // 9. Press and release on the lower half of the drag handle without moving sends nothing.
    void press_and_release_lower_half_of_handle_sends_nothing()
    {
        addList(u"ClickHandle"_s);
        addEntry(u"ClickHandle"_s, u"One"_s);
        addEntry(u"ClickHandle"_s, u"Two"_s);
        addEntry(u"ClickHandle"_s, u"Three"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        QQuickItem *handle = shown(w, u"dragHandle-ent-0001"_s);
        QVERIFY(handle);
        const QPoint lower = handle->mapToScene(QPointF(handle->width() / 2.0, handle->height() * 0.8)).toPoint();
        QTest::mousePress(w, Qt::LeftButton, {}, lower);
        QTest::qWait(50);
        QCOMPARE(objNamed(w, u"entryList"_s)->property("draggingId").toString(), QString());
        QTest::mouseRelease(w, Qt::LeftButton, {}, lower);
        QTest::qWait(150);
        QCOMPARE(postBodies(u"/entries/reorder"_s).size(), 0);
        QCOMPARE(shownIds(w, u"entryRow-"_s), (QStringList{u"ent-0001"_s, u"ent-0002"_s, u"ent-0003"_s}));
    }

    // 10. Dragging row 1 to the upper half of row 3 lands between row 2 and row 3.
    void drag_to_upper_half_of_row_3_lands_between_2_and_3()
    {
        addList(u"DragDown"_s);
        addEntry(u"DragDown"_s, u"One"_s);
        addEntry(u"DragDown"_s, u"Two"_s);
        addEntry(u"DragDown"_s, u"Three"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        QQuickItem *handle = shown(w, u"dragHandle-ent-0001"_s);
        QQuickItem *row3 = shown(w, u"entryRow-ent-0003"_s);
        QVERIFY(handle && row3);
        const QPoint start = centre(handle);
        const QPoint target = row3->mapToScene(QPointF(row3->width() / 2.0, row3->height() * 0.25)).toPoint();
        QTest::mousePress(w, Qt::LeftButton, {}, start);
        QTest::mouseMove(w, QPoint(start.x(), (start.y() + target.y()) / 2), 20);
        QTest::mouseMove(w, target, 20);
        QTest::mouseRelease(w, Qt::LeftButton, {}, target);

        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000), "drag did not send reorder");
        QCOMPARE(bodyIds(postBodies(u"/entries/reorder"_s).first()),
                 (QStringList{u"ent-0002"_s, u"ent-0001"_s, u"ent-0003"_s}));
        QCOMPARE(shownIds(w, u"entryRow-"_s), (QStringList{u"ent-0002"_s, u"ent-0001"_s, u"ent-0003"_s}));
    }

    // 11. Dragging upwards moves the row above the target; Escape cancels an active drag.
    void drag_upwards_and_escape_cancels_drag()
    {
        addList(u"DragUp"_s);
        addEntry(u"DragUp"_s, u"One"_s);
        addEntry(u"DragUp"_s, u"Two"_s);
        addEntry(u"DragUp"_s, u"Three"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        // First test Escape cancels an active drag without reordering
        QQuickItem *handle3 = shown(w, u"dragHandle-ent-0003"_s);
        QQuickItem *row1 = shown(w, u"entryRow-ent-0001"_s);
        QVERIFY(handle3 && row1);
        const QPoint start3 = centre(handle3);
        const QPoint top1 = row1->mapToScene(QPointF(row1->width() / 2.0, row1->height() * 0.2)).toPoint();
        QTest::mousePress(w, Qt::LeftButton, {}, start3);
        QTest::mouseMove(w, top1, 20);
        QVERIFY(waitFor([&] { return objNamed(w, u"entryList"_s)->property("draggingId").toString() == u"ent-0003"_s; }, 2000));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return objNamed(w, u"entryList"_s)->property("draggingId").toString().isEmpty(); }, 2000));
        QTest::mouseRelease(w, Qt::LeftButton, {}, top1);
        QTest::qWait(150);
        QCOMPARE(postBodies(u"/entries/reorder"_s).size(), 0);

        // Now drag row 3 upwards to upper half of row 1 -> lands at index 0
        QTest::mousePress(w, Qt::LeftButton, {}, start3);
        QTest::mouseMove(w, QPoint(start3.x(), (start3.y() + top1.y()) / 2), 20);
        QTest::mouseMove(w, top1, 20);
        QTest::mouseRelease(w, Qt::LeftButton, {}, top1);
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000), "upward drag did not send reorder");
        QCOMPARE(bodyIds(postBodies(u"/entries/reorder"_s).first()),
                 (QStringList{u"ent-0003"_s, u"ent-0001"_s, u"ent-0002"_s}));
        QCOMPARE(shownIds(w, u"entryRow-"_s), (QStringList{u"ent-0003"_s, u"ent-0001"_s, u"ent-0002"_s}));
    }

    // 12. Announcement counts visible rows only, and clears on refusal and list change.
    void announcement_counts_visible_rows_and_clears()
    {
        addList(u"Alpha"_s);
        addList(u"Beta"_s);
        addEntry(u"Alpha"_s, u"First"_s, false);
        addEntry(u"Alpha"_s, u"HiddenDone"_s, true);
        addEntry(u"Alpha"_s, u"Second"_s, false);
        addEntry(u"Beta"_s, u"Other"_s, false);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        QObject *eng = objNamed(w, u"listsEngine"_s);
        QMetaObject::invokeMethod(eng, "setHideDone", Q_ARG(bool, true));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 5000));

        // Move First down -> 2 visible rows, so "2 of 2" (not "3 of 3")
        QMetaObject::invokeMethod(eng, "moveEntry", Q_ARG(QString, u"ent-0001"_s), Q_ARG(bool, false));
        QVERIFY(waitFor([&] { return eng->property("moveAnnouncement").toString().contains(u"2 of 2"_s); }, 5000));
        QVERIFY(!shown(w, u"listsMoveAnnouncement"_s));

        // Switching list clears moveAnnouncement
        QMetaObject::invokeMethod(eng, "selectList", Q_ARG(QString, u"lst-0002"_s));
        QVERIFY(entriesReady(w));
        QCOMPARE(eng->property("moveAnnouncement").toString(), QString());

        // Switch back and trigger a refused reorder -> clears moveAnnouncement
        QMetaObject::invokeMethod(eng, "selectList", Q_ARG(QString, u"lst-0001"_s));
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 5000));
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"method"_s, u"POST"_s}, {u"path"_s, u"/entries/reorder"_s}}}});
        QMetaObject::invokeMethod(eng, "moveEntry", Q_ARG(QString, u"ent-0001"_s), Q_ARG(bool, true));
        QVERIFY(waitFor([&] { return !eng->property("actionError").toString().isEmpty(); }, 5000));
        QCOMPARE(eng->property("moveAnnouncement").toString(), QString());
    }

    // 13. When the filter hides every entry, show EmptyState with Show all action.
    void everything_hidden_shows_filter_empty_state()
    {
        addList(u"Filtered"_s);
        addEntry(u"Filtered"_s, u"Done one"_s, true, u"new"_s);
        QQuickWindow *w = openReady();
        QVERIFY(w && entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));

        QObject *eng = objNamed(w, u"listsEngine"_s);
        QMetaObject::invokeMethod(eng, "setHideDone", Q_ARG(bool, true));
        QVERIFY2(waitFor([&] { return shown(w, u"listsFilterEmpty"_s) != nullptr; }, 5000),
                 "listsFilterEmpty not shown when all entries are hidden");
        QQuickItem *btn = shown(w, u"showAllEntriesButton"_s);
        QVERIFY2(btn != nullptr, "showAllEntriesButton not shown");
        clickItem(w, btn);
        QVERIFY2(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 5000),
                 "clicking Show all did not restore entries");
        QVERIFY(!shown(w, u"listsFilterEmpty"_s));
    }

    // 14. Optional screenshot capture (all sizes dark+light, drag, phone move menu, empty state) when TAOS_LISTS_SHOTS_DIR is set.
    void capture_shots_if_requested()
    {
        const QString dir = qEnvironmentVariable("TAOS_LISTS_SHOTS_DIR");
        if (dir.isEmpty())
            return;
        QDir().mkpath(dir);
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        if (auto *sh = QGuiApplication::styleHints())
            sh->setColorScheme(variant == u"light"_s ? Qt::ColorScheme::Light : Qt::ColorScheme::Dark);

        // First capture empty "No lists yet" on 1280x820, 800x900, and 390x844 (dark only)
        if (variant == u"dark"_s) {
            for (const QSize sz : {QSize(1280, 820), QSize(800, 900), QSize(390, 844)}) {
                QQuickWindow *we = openReady(sz.width(), sz.height());
                QVERIFY(we);
                QTest::qWait(150);
                we->grabWindow().save(u"%1/lists-empty-%2x%3-dark.png"_s.arg(dir).arg(sz.width()).arg(sz.height()));
                m_host->unload();
            }
        }

        addList(u"Release checklist"_s);
        addList(u"Shopping"_s);
        addEntry(u"Release checklist"_s, u"Check wallpaper contrast on lock screen"_s, false, u"actioned"_s);
        addEntry(u"Release checklist"_s, u"Verify phone filter row"_s, false, u"seen"_s);
        addEntry(u"Release checklist"_s, u"Tag build archive"_s, true, u"new"_s);
        addEntry(u"Release checklist"_s, u"Write release notes"_s, false, u"discuss"_s);

        // Desktop / mid / wide sizes with entries
        for (const QSize sz : {QSize(1280, 820), QSize(800, 900), QSize(1920, 1080), QSize(3840, 1200)}) {
            QQuickWindow *wd = openReady(sz.width(), sz.height());
            QVERIFY(wd && entriesReady(wd));
            QVERIFY(waitFor([&] { return shownIds(wd, u"entryRow-"_s).size() == 4; }, 8000));
            QTest::qWait(150);
            wd->grabWindow().save(u"%1/tab-lists-%2x%3-%4.png"_s.arg(dir).arg(sz.width()).arg(sz.height()).arg(variant));
            if (variant == u"dark"_s && sz == QSize(1280, 820)) {
                // Capture mid-drag state showing drop indicator between row 2 and row 3
                QQuickItem *handle = shown(wd, u"dragHandle-ent-0001"_s);
                QQuickItem *row3 = shown(wd, u"entryRow-ent-0003"_s);
                QVERIFY(handle && row3);
                const QPoint start = centre(handle);
                const QPoint target = row3->mapToScene(QPointF(row3->width() / 2.0, row3->height() * 0.25)).toPoint();
                QTest::mousePress(wd, Qt::LeftButton, {}, start);
                QTest::mouseMove(wd, QPoint(start.x(), (start.y() + target.y()) / 2), 20);
                QTest::mouseMove(wd, target, 20);
                QVERIFY(waitFor([&] { return objNamed(wd, u"entryList"_s)->property("draggingId").toString() == u"ent-0001"_s; }, 2000));
                QTest::qWait(150);
                wd->grabWindow().save(dir + u"/lists-drag-dark.png"_s);
                QTest::keyClick(wd, Qt::Key_Escape);
                QTest::mouseRelease(wd, Qt::LeftButton, {}, target);
            }
            m_host->unload();
        }

        // Phone 390x844 with entries (+ Move menu open in dark)
        QQuickWindow *wp = openReady(390, 844);
        QVERIFY(wp);
        QVERIFY(waitFor([&] { return shown(wp, u"listRow-lst-0001"_s) != nullptr; }, 8000));
        clickItem(wp, shown(wp, u"listRow-lst-0001"_s));
        QVERIFY(entriesReady(wp));
        QVERIFY(waitFor([&] { return shownIds(wp, u"entryRow-"_s).size() == 4; }, 8000));
        QTest::qWait(150);
        wp->grabWindow().save(u"%1/tab-lists-390x844-%2.png"_s.arg(dir, variant));
        if (variant == u"dark"_s) {
            QQuickItem *moveBtn = shown(wp, u"moveEntryButton-ent-0001"_s);
            QVERIFY(moveBtn);
            clickItem(wp, moveBtn);
            QVERIFY(waitFor([&] { return shown(wp, u"moveMenu-ent-0001"_s) != nullptr; }, 3000));
            QTest::qWait(150);
            wp->grabWindow().save(dir + u"/lists-phone-move-dark.png"_s);
        }
        m_host->unload();
    }
};

QTEST_MAIN(TstProjectsListsOrder)
#include "tst_projects_lists_order.moc"

// SPDX-License-Identifier: AGPL-3.0-or-later
// The Lists tab of the Projects app, second part: answers that arrive late while something is written, loaded in an offscreen engine against the fake controller
// (lists/tests/fake_lists.py mirrors routes/project_lists.py): the rail of lists with open counts, creating a
// list, deleting one after a confirm, quick add that keeps the focus, ticking off with a rollback when refused,
// late answers dropped, the phone's two pages, refresh on F5 and on coming back, and the keys.
#include <QAccessible>
#include <QDir>
#include <QFile>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>
#include <algorithm>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
QStringList g_warnings;
QtMessageHandler g_prevHandler = nullptr;
void listsHandler(QtMsgType t, const QMessageLogContext &c, const QString &m)
{
    if (m.contains(u"Unable to assign [undefined]"_s) || m.contains(u"no glyph named"_s)
        || ((t == QtWarningMsg || t == QtCriticalMsg) && (m.contains(u"lists/"_s) || m.contains(u"ListsTab"_s)
                                                         || m.contains(u"ListRail"_s) || m.contains(u"EntryRow"_s))))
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
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QList<QQuickItem *> shownPrefix(QQuickWindow *w, const QString &prefix)
{
    QList<QQuickItem *> rows = findItems(w->contentItem(), [&](QQuickItem *i) {
        return i->objectName().startsWith(prefix) && i->isVisible() && i->height() > 0 && i->width() > 0;
    });
    std::sort(rows.begin(), rows.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene({0, 0}).y() < b->mapToScene({0, 0}).y(); });
    return rows;
}
QStringList shownIds(QQuickWindow *w, const QString &prefix)
{
    QStringList out;
    for (QQuickItem *r : shownPrefix(w, prefix))
        out << r->objectName().mid(prefix.size());
    return out;
}
QQuickItem *withText(QQuickWindow *w, const QString &text)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->isVisible() && i->property("text").toString().contains(text);
    });
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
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
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
bool pick(QQuickWindow *w, const QString &id)
{
    QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
    return reg && QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, id));
}
QString currentTab(QQuickWindow *w)
{
    QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
    return reg ? reg->property("currentId").toString() : QString();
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
// Items that pass the right edge of the window, or stick out of a parent that clips.
QStringList pastRightEdge(QQuickWindow *w)
{
    QStringList out;
    QQuickItem *page = pageOf(w);
    if (!page)
        return {u"no page"_s};
    QList<QQuickItem *> all = findItems(page, [](QQuickItem *) { return true; });
    for (QQuickItem *i : all) {
        // a touch target reaches past its control but draws nothing
        if (!i->isVisible() || i->width() <= 0 || i->height() <= 0 || QByteArray(i->metaObject()->className()).startsWith("TouchTarget"))
            continue;
        const QRectF r = i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
        if (r.right() > w->width() + 1)
            out << u"%1 right %2"_s.arg(i->objectName().isEmpty() ? QString::fromLatin1(i->metaObject()->className()) : i->objectName()).arg(r.right());
    }
    return out;

} // namespace
} // namespace

class TstProjectsListsLate : public QObject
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
    void listsControl(const QJsonObject &o) { control({{u"lists"_s, o}}); }
    QJsonArray listReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"list_reqs"_s).toArray();
    }
    int countReqs(const QString &method, const QString &pathEnd = {}, const QString &contains = {})
    {
        int n = 0;
        for (const QJsonValue &v : listReqs()) {
            const QJsonObject o = v.toObject();
            const QString p = o.value(u"path"_s).toString();
            if (o.value(u"method"_s).toString() == method && (pathEnd.isEmpty() || p.endsWith(pathEnd))
                && (contains.isEmpty() || p.contains(contains)))
                ++n;
        }
        return n;
    }
    void addLists(const QStringList &titles, const QString &project = u"prj-taos"_s)
    {
        QJsonArray a;
        for (const QString &t : titles)
            a << QJsonObject{{u"title"_s, t}, {u"project_id"_s, project}};
        listsControl({{u"add_lists"_s, a}});
    }
    void addEntries(const QString &list, const QStringList &texts, bool done = false)
    {
        QJsonArray a;
        for (const QString &t : texts)
            a << QJsonObject{{u"list"_s, list}, {u"text"_s, t}, {u"done"_s, done}};
        listsControl({{u"add_entries"_s, a}});
    }
    bool engineDone(QQuickWindow *w, const QString &text)
    {
        QObject *e = objNamed(w, u"listsEngine"_s);
        if (!e)
            return false;
        for (const QVariant &v : e->property("entries").toList())
            if (v.toMap().value(u"text"_s).toString() == text)
                return v.toMap().value(u"done"_s).toBool();
        return false;
    }
    QQuickWindow *openApp(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        return w;
    }
    QQuickWindow *openTab(int width, int height)
    {
        QQuickWindow *w = openApp(width, height);
        if (!w)
            return nullptr;
        if (!waitFor([&] { QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s); return reg && reg->property("ids").toStringList().contains(u"lists"_s); }, 8000))
            return nullptr;
        pick(w, u"lists"_s);
        if (!waitFor([&] { auto *p = pageOf(w); return p && p->isVisible() && objNamed(w, u"listsEngine"_s); }, 8000))
            return nullptr;
        return w;
    }
    QQuickWindow *openReady(int width = 1280, int height = 820)
    {
        QQuickWindow *w = openTab(width, height);
        QObject *eng = w ? objNamed(w, u"listsEngine"_s) : nullptr;
        if (!eng || !waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000))
            return nullptr;
        return w;
    }
    bool entriesReady(QQuickWindow *w)
    {
        QObject *eng = objNamed(w, u"listsEngine"_s);
        return eng && waitFor([&] { return eng->property("entriesState").toString() == u"ready"_s; }, 8000);
    }
    // Creates a list through the page: New list, type the name, Create.
    bool createList(QQuickWindow *w, const QString &title)
    {
        QQuickItem *b = steady(w, u"newListButton"_s);
        if (!b)
            return false;
        clickItem(w, b);
        QQuickItem *f = steady(w, u"newListField"_s);
        if (!f)
            return false;
        f->forceActiveFocus();
        for (const QChar c : title)
            QTest::keyClick(w, c.toLatin1());
        QTest::keyClick(w, Qt::Key_Return);
        return true;
    }
    bool quickAdd(QQuickWindow *w, const QString &text)
    {
        QQuickItem *f = shown(w, u"quickAddField"_s);
        if (!f)
            return false;
        f->forceActiveFocus();
        for (const QChar c : text)
            QTest::keyClick(w, c == u' ' ? Qt::Key_Space : c.toLatin1());
        QTest::keyClick(w, Qt::Key_Return);
        return true;
    }


    QStringList engineTexts(QQuickWindow *w)
    {
        QStringList out;
        QObject *e = objNamed(w, u"listsEngine"_s);
        if (e)
            for (const QVariant &v : e->property("entries").toList())
                out << v.toMap().value(u"text"_s).toString();
        return out;
    }
    QString countOf(QQuickWindow *w, const QString &listId)
    {
        QQuickItem *r = shown(w, u"listRow-"_s + listId);
        return r ? r->property("countText").toString() : u"<none>"_s;
    }
    int entriesGets(const QString &listId) { return countReqs(u"GET"_s, u"/entries"_s, u"/"_s + listId + u"/"_s); }

private Q_SLOTS:
    void initTestCase()
    {
        g_prevHandler = qInstallMessageHandler(listsHandler);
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
        control({{u"seed"_s, true}});
        listsControl({{u"seed"_s, true}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
        g_warnings.clear();
    }
    void cleanup() { m_host->unload(); }

    // An entry added while the entries of the list are still on their way must not lose the rows still coming.
    void an_add_while_entries_load_keeps_the_rows()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Bins"_s, u"Dishes"_s});
        listsControl({{u"hold_entries_ms"_s, 2500}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return entriesGets(u"lst-0001"_s) >= 1; }, 8000));
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QVERIFY(QMetaObject::invokeMethod(eng, "addEntry", Q_ARG(QString, u"Windows"_s)));
        QVERIFY(waitFor([&] { return countReqs(u"POST"_s, u"/entries"_s) == 1 && !eng->property("addingEntry").toBool(); }, 8000));
        listsControl({{u"hold_entries_ms"_s, 0}});
        QVERIFY2(waitFor([&] { return engineTexts(w).contains(u"Bins"_s) && engineTexts(w).contains(u"Dishes"_s); }, 10000),
                 qPrintable(engineTexts(w).join(u", "_s)));
        QTest::qWait(500);
        QCOMPARE(engineTexts(w), (QStringList{u"Bins"_s, u"Dishes"_s, u"Windows"_s}));
        QCOMPARE(eng->property("entriesState").toString(), u"ready"_s);
        QCOMPARE(shownIds(w, u"entryRow-"_s).size(), 3);
    }

    // An entry removed while the entries are still on their way must not lose the rows still coming.
    void a_remove_while_entries_load_keeps_the_rows()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Bins"_s, u"Dishes"_s, u"Windows"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }));
        listsControl({{u"hold_entries_ms"_s, 2500}});
        const int before = entriesGets(u"lst-0001"_s);
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY(waitFor([&] { return entriesGets(u"lst-0001"_s) > before; }, 8000));
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QVERIFY(QMetaObject::invokeMethod(eng, "deleteEntry", Q_ARG(QString, u"ent-0002"_s)));
        QVERIFY(waitFor([&] { return countReqs(u"DELETE"_s, u"/entries/ent-0002"_s) == 1; }, 8000));
        QTest::qWait(300);
        listsControl({{u"hold_entries_ms"_s, 0}});
        QVERIFY2(waitFor([&] { return engineTexts(w) == QStringList({u"Bins"_s, u"Windows"_s}); }, 10000),
                 qPrintable(engineTexts(w).join(u", "_s)));
        QTest::qWait(3000);
        QCOMPARE(engineTexts(w), (QStringList{u"Bins"_s, u"Windows"_s}));
    }

    // A refresh asked before a tick and answered after it must not put the old done value or count back.
    void a_late_refresh_does_not_undo_a_tick()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Bins"_s, u"Dishes"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2 && countOf(w, u"lst-0001"_s) == u"2"_s; }, 8000));
        listsControl({{u"hold_entries_ms"_s, 2500}});
        const int before = entriesGets(u"lst-0001"_s);
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY(waitFor([&] { return entriesGets(u"lst-0001"_s) >= before + 2; }, 8000));
        QQuickItem *box = steady(w, u"entryDone-ent-0001"_s);
        QVERIFY(box);
        clickItem(w, box);
        QVERIFY(waitFor([&] { return engineDone(w, u"Bins"_s); }, 8000));
        QTest::qWait(3500);
        listsControl({{u"hold_entries_ms"_s, 0}});
        QTest::qWait(3000);
        QVERIFY2(engineDone(w, u"Bins"_s), "the late answer put the old done value back");
        QVERIFY(shown(w, u"entryDone-ent-0001"_s)->property("checked").toBool());
        QCOMPARE(countOf(w, u"lst-0001"_s), u"1"_s);
    }

    // Deleting a list while the counts of the others are on their way must not leave those counts blank.
    void a_delete_keeps_the_other_counts()
    {
        addLists({u"Alpha"_s, u"Beta"_s, u"Gamma"_s});
        addEntries(u"Beta"_s, {u"b1"_s, u"b2"_s});
        addEntries(u"Gamma"_s, {u"g1"_s});
        listsControl({{u"hold_entries_ms"_s, 3000}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 3; }, 8000));
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QVERIFY(QMetaObject::invokeMethod(eng, "deleteList", Q_ARG(QString, u"lst-0001"_s)));
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 2; }, 8000));
        listsControl({{u"hold_entries_ms"_s, 0}});
        QVERIFY2(waitFor([&] { return countOf(w, u"lst-0002"_s) == u"2"_s && countOf(w, u"lst-0003"_s) == u"1"_s; }, 12000),
                 qPrintable(countOf(w, u"lst-0002"_s) + u" "_s + countOf(w, u"lst-0003"_s)));
    }

    // A refused add for a list that is no longer chosen does not put its text into another list's quick add.
    void a_refused_add_stays_with_its_list()
    {
        addLists({u"Alpha"_s, u"Beta"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QCOMPARE(objNamed(w, u"listsEngine"_s)->property("selectedListId").toString(), u"lst-0001"_s);
        listsControl({{u"hold_write_ms"_s, 4000}});
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"POST"_s}, {u"path"_s, u"/entries"_s}}}});
        QVERIFY(quickAdd(w, u"Alpha text"_s));
        QObject *e0 = objNamed(w, u"listsEngine"_s);
        QVERIFY(QMetaObject::invokeMethod(e0, "selectList", Q_ARG(QString, u"lst-0002"_s)));
        QVERIFY(waitFor([&] { return objNamed(w, u"listsEngine"_s)->property("selectedListId").toString() == u"lst-0002"_s; }));
        QQuickItem *msg = nullptr;
        QVERIFY(waitFor([&] { msg = shown(w, u"listsActionError"_s); return msg != nullptr; }, 8000));
        QTest::qWait(300);
        const QString t = msg->property("text").toString();
        QQuickItem *box = shown(w, u"quickAddField"_s);
        QVERIFY(box);
        QVERIFY2(box->property("text").toString().isEmpty(), qPrintable(box->property("text").toString()));
        QVERIFY2(!t.contains(u"back in the box"_s), qPrintable(t));
        QVERIFY2(!t.contains(u"boom"_s), qPrintable(t));
        listsControl({{u"hold_write_ms"_s, 0}});
    }

    // Space ticks the row the keyboard is on, and the focus stays on that row.
    void space_keeps_the_focus_on_the_row()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"First"_s, u"Second"_s, u"Third"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }));
        QQuickItem *second = steady(w, u"entryRow-ent-0002"_s);
        QVERIFY(second);
        second->forceActiveFocus();
        QCOMPARE(focusedName(w), u"entryRow-ent-0002"_s);
        QTest::keyClick(w, Qt::Key_Space);
        QVERIFY(waitFor([&] { return engineDone(w, u"Second"_s); }, 8000));
        QTest::qWait(600);
        QCOMPARE(focusedName(w), u"entryRow-ent-0002"_s);
        QTest::keyClick(w, Qt::Key_Down);
        QVERIFY2(waitFor([&] { return focusedName(w) == u"entryRow-ent-0003"_s; }), qPrintable(focusedName(w)));
    }

    // An add answered after another list was chosen does not take that list's entries away.
    void an_add_answered_late_leaves_the_other_list_alone()
    {
        addLists({u"Alpha"_s, u"Beta"_s});
        addEntries(u"Beta"_s, {u"Beta one"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        listsControl({{u"hold_write_ms"_s, 1000}, {u"hold_entries_ms"_s, 2500}});
        QVERIFY(quickAdd(w, u"Late"_s));
        QObject *e = objNamed(w, u"listsEngine"_s);
        QVERIFY(QMetaObject::invokeMethod(e, "selectList", Q_ARG(QString, u"lst-0002"_s)));
        QVERIFY2(waitFor([&] { return engineTexts(w) == QStringList{u"Beta one"_s}; }, 8000), qPrintable(engineTexts(w).join(u'|')));
        QCOMPARE(e->property("entriesState").toString(), u"ready"_s);
    }

    // A list that could not be made says so where the person is: with no list yet, and on a phone.
    void a_refused_new_list_says_so_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<bool>("oneList");
        QTest::newRow("wide, no list yet") << 1280 << false;
        QTest::newRow("phone, on the page of lists") << 390 << true;
    }
    void a_refused_new_list_says_so()
    {
        QFETCH(int, width);
        QFETCH(bool, oneList);
        if (oneList)
            addLists({u"Alpha"_s});
        QQuickWindow *w = openReady(width, 820);
        QVERIFY2(w, "lists tab did not open");
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"POST"_s}}}});
        QVERIFY(createList(w, u"Garden"_s));
        QVERIFY2(waitFor([&] { return shown(w, u"listsActionError"_s) != nullptr; }, 8000), "nothing says that the list was not created");
        QVERIFY(!shown(w, u"listsActionError"_s)->property("text").toString().contains(u"boom"_s));
    }

    // On a phone a refused delete goes back to the page of lists: the message has to show there.
    void a_refused_delete_says_so_on_a_phone()
    {
        addLists({u"Alpha"_s});
        QQuickWindow *w = openReady(390, 844);
        QVERIFY2(w, "lists tab did not open");
        QQuickItem *row = steady(w, u"listRow-lst-0001"_s);
        QVERIFY(row);
        // Delete on the row opens the list with the question in view
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Delete);
        QQuickItem *yes = steady(w, u"confirmDeleteListButton"_s);
        QVERIFY2(yes, "the question before the delete is not shown");
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"DELETE"_s}}}});
        clickItem(w, yes);
        QVERIFY2(waitFor([&] { return shown(w, u"listsActionError"_s) != nullptr; }, 8000), "nothing says that the list was not deleted");
        QVERIFY(shown(w, u"listRow-lst-0001"_s));
    }
};

QTEST_MAIN(TstProjectsListsLate)
#include "tst_projects_lists_late.moc"

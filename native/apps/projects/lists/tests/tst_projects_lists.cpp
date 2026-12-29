// SPDX-License-Identifier: AGPL-3.0-or-later
// The Lists tab of the Projects app, loaded in an offscreen engine against the fake controller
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
// Every visible item in the window, including popups (which Qt moves to the window overlay when open).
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
        if (i->objectName() == name && i->isVisible() && i->width() > 0)
            return i;
    return nullptr;
}
QList<QQuickItem *> shownPrefix(QQuickWindow *w, const QString &prefix)
{
    QList<QQuickItem *> rows;
    for (QQuickItem *i : allItems(w))
        if (i->objectName().startsWith(prefix) && i->isVisible() && i->height() > 0 && i->width() > 0)
            rows.append(i);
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
    for (QQuickItem *i : allItems(w))
        if (i->isVisible() && i->property("text").toString().contains(text))
            return i;
    return nullptr;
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
}
} // namespace

class TstProjectsLists : public QObject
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
    // An entry whose words were edited before: its text differs from the words it was made with.
    void addEditedEntry(const QString &list, const QString &text, const QString &original)
    {
        QJsonArray one;
        one.append(QJsonObject{{u"list"_s, list}, {u"text"_s, text}, {u"original_text"_s, original}});
        listsControl({{u"add_entries"_s, one}});
    }
    // The bodies of the PATCH requests that ended in `pathEnd`, most recent last.
    QJsonArray patchBodies(const QString &pathEnd)
    {
        QJsonArray out;
        for (const QJsonValue &v : listReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == u"PATCH"_s && o.value(u"path"_s).toString().endsWith(pathEnd))
                out << o.value(u"body"_s);
        }
        return out;
    }
    QJsonArray patchBodies(const char *pathEnd) { return patchBodies(QString::fromLatin1(pathEnd)); }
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

// The bodies of the POST requests that ended in `pathEnd`, most recent last.
    QJsonArray postBodies(const QString &pathEnd)
    {
        QJsonArray out;
        for (const QJsonValue &v : listReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == u"POST"_s && o.value(u"path"_s).toString().endsWith(pathEnd))
                out << o.value(u"body"_s);
        }
        return out;
    }
    // the ids of the rows the engine holds, in order
    QStringList engineOrder(QQuickWindow *w)
    {
        QObject *e = objNamed(w, u"listsEngine"_s);
        QStringList out;
        for (const QVariant &v : e->property("entries").toList())
            out << v.toMap().value(u"id"_s).toString();
        return out;
    }
    // Moves the focused row with Alt+Down and waits for the move.
    bool moveAltDown(QQuickWindow *w, const QString &rowId)
    {
        QQuickItem *row = steady(w, u"entryRow-"_s + rowId);
        if (!row)
            return false;
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down, Qt::AltModifier);
        return true;
    }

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

    // 1: a list is created from the rail, and deleted only after a confirm that names it and its entries.
    void create_and_delete_after_confirm()
    {
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY2(createList(w, u"Shopping"_s), "could not create a list");
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 1; }, 8000));
        QVERIFY(withText(w, u"Shopping"_s));
        QCOMPARE(countReqs(u"POST"_s, u"/lists"_s), 1);

        const QString row = u"listRow-"_s + shownIds(w, u"listRow-"_s).first();
        QQuickItem *r = steady(w, row);
        QVERIFY(r);
        clickItem(w, r);
        addEntries(u"Shopping"_s, {u"Milk"_s, u"Bread"_s});
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QMetaObject::invokeMethod(eng, "refresh");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 8000));

        QQuickItem *del = steady(w, u"deleteListButton"_s);
        QVERIFY2(del, "no delete list button");
        clickItem(w, del);
        QVERIFY2(steady(w, u"confirmDeleteListButton"_s), "no confirm");
        QQuickItem *confirmText = shown(w, u"deleteListConfirmText"_s);
        QVERIFY2(confirmText, "no confirm text");
        const QString words = confirmText->property("text").toString();
        QVERIFY2(words.contains(u"Shopping"_s), qPrintable(words));
        QVERIFY2(words.contains(u"2 entries"_s), qPrintable(words));
        // nothing is deleted before the confirm
        QCOMPARE(countReqs(u"DELETE"_s), 0);
        clickItem(w, steady(w, u"cancelDeleteListButton"_s));
        QVERIFY(waitFor([&] { return !shown(w, u"confirmDeleteListButton"_s); }));
        QCOMPARE(shownIds(w, u"listRow-"_s).size(), 1);

        clickItem(w, steady(w, u"deleteListButton"_s));
        QQuickItem *yes = steady(w, u"confirmDeleteListButton"_s);
        QVERIFY(yes);
        clickItem(w, yes);
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).isEmpty(); }, 8000));
        QCOMPARE(countReqs(u"DELETE"_s), 1);
        QVERIFY(withText(w, u"No lists yet"_s));
    }

    // 2: three entries typed in a row: each shows at once and the quick add keeps the focus.
    void three_entries_in_a_row_keep_the_focus()
    {
        addLists({u"Packing"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QQuickItem *f = steady(w, u"quickAddField"_s);
        QVERIFY2(f, "no quick add field");
        for (const QString &t : {u"Tent"_s, u"Torch"_s, u"Map"_s}) {
            QVERIFY(quickAdd(w, t));
            QVERIFY2(waitFor([&] { return withText(w, t) != nullptr; }, 8000), qPrintable(t));
            QVERIFY2(waitFor([&] { return focusedName(w) == u"quickAddField"_s; }, 3000), qPrintable(focusedName(w)));
            QCOMPARE(f->property("text").toString(), QString());
        }
        QCOMPARE(shownIds(w, u"entryRow-"_s).size(), 3);
        QCOMPARE(countReqs(u"POST"_s, u"/entries"_s), 3);
        // stored order
        QStringList texts;
        for (QQuickItem *r : shownPrefix(w, u"entryRow-"_s))
            texts << r->property("entryText").toString();
        QCOMPARE(texts, (QStringList{u"Tent"_s, u"Torch"_s, u"Map"_s}));
    }

    // 3: a tick shows at once; when the controller refuses it, it rolls back with a plain message.
    void a_refused_tick_rolls_back()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Bins"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QQuickItem *box = steady(w, u"entryDone-"_s + id);
        QVERIFY2(box, "no done box");
        QVERIFY(!box->property("checked").toBool());

        listsControl({{u"hold_write_ms"_s, 1200}});
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"PATCH"_s}}}});
        clickItem(w, box);
        QVERIFY2(waitFor([&] { QQuickItem *b = shown(w, u"entryDone-"_s + id); return b && b->property("checked").toBool(); }, 800), "tick did not show at once");
        QVERIFY2(waitFor([&] { QQuickItem *b = shown(w, u"entryDone-"_s + id); return b && !b->property("checked").toBool(); }, 8000), "tick did not roll back");
        QQuickItem *msg = shown(w, u"listsActionError"_s);
        QVERIFY2(msg, "no message after the refusal");
        const QString t = msg->property("text").toString();
        QVERIFY2(!t.isEmpty() && !t.contains(u"boom"_s) && !t.contains(u'{'), qPrintable(t));
        QVERIFY(!engineDone(w, u"Bins"_s));
        listsControl({{u"hold_write_ms"_s, 0}});

        // a tick the controller accepts stays
        box = steady(w, u"entryDone-"_s + id);
        clickItem(w, box);
        QVERIFY(waitFor([&] { return engineDone(w, u"Bins"_s); }, 8000));
        QTest::qWait(300);
        QVERIFY(shown(w, u"entryDone-"_s + id)->property("checked").toBool());
    }

    // 4: the entries of a list left before its answer came do not replace the list now shown.
    void a_late_list_answer_is_dropped()
    {
        addLists({u"Alpha"_s, u"Beta"_s});
        addEntries(u"Alpha"_s, {u"Alpha one"_s});
        addEntries(u"Beta"_s, {u"Beta one"_s, u"Beta two"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QCOMPARE(shownIds(w, u"listRow-"_s), (QStringList{u"lst-0001"_s, u"lst-0002"_s}));

        listsControl({{u"hold_entries_ms"_s, 1500}});
        clickItem(w, steady(w, u"listRow-lst-0001"_s));
        QTest::qWait(150);
        listsControl({{u"hold_entries_ms"_s, 0}});
        clickItem(w, steady(w, u"listRow-lst-0002"_s));
        QVERIFY(waitFor([&] { return withText(w, u"Beta two"_s) != nullptr; }, 8000));
        QTest::qWait(2200);
        QVERIFY2(!withText(w, u"Alpha one"_s), "the late answer of Alpha replaced Beta");
        QCOMPARE(shownIds(w, u"entryRow-"_s).size(), 2);
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QCOMPARE(eng->property("selectedListId").toString(), u"lst-0002"_s);
    }

    // 5: on a phone the rail is the first page, a list the second, and Back returns.
    void phone_goes_list_then_entries()
    {
        addLists({u"Garden"_s, u"Kitchen"_s});
        addEntries(u"Kitchen"_s, {u"Plates"_s});
        QQuickWindow *w = openReady(390, 844);
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 2; }));
        QVERIFY2(shown(w, u"listsRail"_s), "rail not shown first");
        QVERIFY2(!shown(w, u"quickAddField"_s), "entries shown on the first page");
        QVERIFY(!shown(w, u"listsBackButton"_s));

        clickItem(w, steady(w, u"listRow-lst-0002"_s));
        QVERIFY2(waitFor([&] { return shown(w, u"quickAddField"_s) != nullptr; }), "list did not open");
        QVERIFY(waitFor([&] { return withText(w, u"Plates"_s) != nullptr; }));
        QVERIFY2(!shown(w, u"listsRail"_s), "rail still shown on the second page");
        QQuickItem *back = steady(w, u"listsBackButton"_s);
        QVERIFY2(back, "no Back");
        QVERIFY(back->height() >= 44 && back->width() >= 44);
        clickItem(w, back);
        QVERIFY(waitFor([&] { return shown(w, u"listsRail"_s) != nullptr; }));
        QVERIFY(!shown(w, u"quickAddField"_s));
        // Esc goes back too
        clickItem(w, steady(w, u"listRow-lst-0001"_s));
        QVERIFY(waitFor([&] { return shown(w, u"listsBackButton"_s) != nullptr; }));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return shown(w, u"listsRail"_s) != nullptr; }));
    }

    // The real app page at desktop, middle and phone width: rows are visible and nothing passes the right edge.
    void the_page_fits_at_1280_800_and_390()
    {
        addLists({u"Weekend jobs around the house"_s, u"Groceries"_s});
        addEntries(u"Weekend jobs around the house"_s, {u"Fix the back gate hinge before the rain comes"_s, u"Paint the shed"_s});
        for (const QSize s : {QSize(1280, 820), QSize(800, 900), QSize(390, 844)}) {
            QQuickWindow *w = openReady(s.width(), s.height());
            QVERIFY2(w, qPrintable(u"lists tab did not open at %1"_s.arg(s.width())));
            QCOMPARE(w->width(), s.width());
            QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 2; }, 8000));
            if (s.width() < 700) {
                QStringList railOver;
                int railCalm = 0;
                waitFor([&] {
                    railOver = pastRightEdge(w);
                    railCalm = railOver.isEmpty() ? railCalm + 1 : 0;
                    QTest::qWait(150);
                    return railCalm >= 2;
                }, 6000);
                QVERIFY2(pastRightEdge(w).isEmpty(), qPrintable(pastRightEdge(w).join(u", "_s)));
                clickItem(w, steady(w, u"listRow-lst-0001"_s));
            }
            QVERIFY(entriesReady(w));
            QVERIFY2(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 8000), qPrintable(u"no entries at %1"_s.arg(s.width())));
            // wait until the layout has settled: nothing past the edge on two checks in a row
            QStringList over;
            int calm = 0;
            waitFor([&] {
                over = pastRightEdge(w);
                calm = over.isEmpty() ? calm + 1 : 0;
                QTest::qWait(150);
                return calm >= 2;
            }, 6000);
            over = pastRightEdge(w);
            QVERIFY2(over.isEmpty(), qPrintable(u"%1: "_s.arg(s.width()) + over.join(u", "_s)));
            for (QQuickItem *r : shownPrefix(w, u"entryRow-"_s))
                QVERIFY2(r->height() >= (s.width() < 700 ? 44 : 28), qPrintable(QString::number(r->height())));
            m_host->unload();
        }
    }

    void no_qml_warnings_on_the_page()
    {
        addLists({u"One"_s});
        addEntries(u"One"_s, {u"Thing"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QTest::qWait(300);
        w->resize(390, 844);
        QTest::qWait(500);
        w->resize(800, 900);
        QTest::qWait(500);
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n')));
    }

    // The rail shows how many entries are still open; unknown is not shown as zero.
    void the_rail_shows_open_counts()
    {
        addLists({u"Alpha"_s, u"Beta"_s});
        addEntries(u"Alpha"_s, {u"a"_s, u"b"_s});
        addEntries(u"Alpha"_s, {u"c"_s}, true);
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] {
            QQuickItem *r = shown(w, u"listRow-lst-0001"_s);
            return r && r->property("countText").toString() == u"2"_s;
        }, 8000));
        // each list's count has its own answer
        QVERIFY(waitFor([&] {
            QQuickItem *b = shown(w, u"listRow-lst-0002"_s);
            return b && b->property("countText").toString() == u"0"_s;
        }, 8000));
    }

    void f5_and_coming_back_refresh()
    {
        addLists({u"Alpha"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        const int before = countReqs(u"GET"_s, u"/lists"_s);
        addLists({u"Later"_s});
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 2; }, 8000));
        QVERIFY(countReqs(u"GET"_s, u"/lists"_s) > before);

        pick(w, u"board"_s);
        QVERIFY(waitFor([&] { return currentTab(w) == u"board"_s; }));
        addEntries(u"Alpha"_s, {u"Fresh"_s});
        const int mid = countReqs(u"GET"_s, u"/lists"_s);
        pick(w, u"lists"_s);
        QVERIFY(waitFor([&] { return withText(w, u"Fresh"_s) != nullptr; }, 8000));
        QVERIFY(countReqs(u"GET"_s, u"/lists"_s) > mid);
        // the chosen list stays chosen
        QCOMPARE(objNamed(w, u"listsEngine"_s)->property("selectedListId").toString(), u"lst-0001"_s);
    }

    void no_work_while_not_active()
    {
        addLists({u"Alpha"_s});
        addEntries(u"Alpha"_s, {u"x"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        pick(w, u"board"_s);
        QVERIFY(waitFor([&] { return currentTab(w) == u"board"_s; }));
        QTest::qWait(300);
        const int before = listReqs().size();
        QTest::keyClick(w, Qt::Key_F5);
        QTest::qWait(800);
        QCOMPARE(listReqs().size(), before);

        // another project chosen while the tab is away: nothing is asked, and coming back loads it
        QMetaObject::invokeMethod(w->findChild<QObject *>(u"engine"_s), "selectProject", Q_ARG(QString, u"prj-empty"_s));
        QTest::qWait(800);
        QCOMPARE(listReqs().size(), before);
        pick(w, u"lists"_s);
        QVERIFY(waitFor([&] { return listReqs().size() > before; }, 8000));
        QObject *eng = objNamed(w, u"listsEngine"_s);
        QVERIFY(eng);
        QVERIFY2(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000), "loading stuck");
        QCOMPARE(eng->property("projectId").toString(), u"prj-empty"_s);
    }

    void a_failed_refresh_keeps_the_rows()
    {
        addLists({u"Alpha"_s});
        addEntries(u"Alpha"_s, {u"Keep me"_s, u"And me"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }));
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"raw failure text"_s}, {u"method"_s, u"GET"_s}}}});
        QTest::keyClick(w, Qt::Key_F5);
        QQuickItem *line = nullptr;
        QVERIFY(waitFor([&] { line = shown(w, u"listsRefreshError"_s); return line != nullptr; }, 8000));
        QCOMPARE(shownIds(w, u"entryRow-"_s).size(), 2);
        QCOMPARE(shownIds(w, u"listRow-"_s).size(), 1);
        QVERIFY(withText(w, u"Keep me"_s));
        const QString t = line->property("text").toString();
        QVERIFY2(!t.contains(u"raw failure"_s) && !t.contains(u"500"_s), qPrintable(t));
        QCOMPARE(objNamed(w, u"listsEngine"_s)->property("state").toString(), u"ready"_s);
        // the next good refresh clears the line
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY(waitFor([&] { return shown(w, u"listsRefreshError"_s) == nullptr; }, 8000));
    }

    void the_keys_add_tick_and_ask()
    {
        addLists({u"Alpha"_s});
        addEntries(u"Alpha"_s, {u"First"_s, u"Second"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }));

        // Ctrl+N: a new entry, the quick add takes the focus
        QQuickItem *rail = steady(w, u"listRow-lst-0001"_s);
        rail->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_N, Qt::ControlModifier);
        QVERIFY2(waitFor([&] { return focusedName(w) == u"quickAddField"_s; }), qPrintable(focusedName(w)));

        // arrows move in the entries, Space ticks the current one
        const QStringList ids = shownIds(w, u"entryRow-"_s);
        QQuickItem *first = steady(w, u"entryRow-"_s + ids.first());
        QVERIFY(first);
        first->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);
        QVERIFY2(waitFor([&] { return focusedName(w) == u"entryRow-"_s + ids.last(); }), qPrintable(focusedName(w)));
        QTest::keyClick(w, Qt::Key_Space);
        QVERIFY(waitFor([&] { return engineDone(w, u"Second"_s); }, 8000));
        QTest::keyClick(w, Qt::Key_Up);
        QVERIFY(waitFor([&] { return focusedName(w) == u"entryRow-"_s + ids.first(); }));

        // Delete asks before removing the entry
        QTest::keyClick(w, Qt::Key_Delete);
        QVERIFY2(steady(w, u"confirmRemoveEntryButton"_s), "Delete did not ask");
        QCOMPARE(countReqs(u"DELETE"_s), 0);
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !shown(w, u"confirmRemoveEntryButton"_s); }));
        QCOMPARE(shownIds(w, u"entryRow-"_s).size(), 2);
        QQuickItem *again = steady(w, u"entryRow-"_s + ids.first());
        again->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Delete);
        QQuickItem *yes = steady(w, u"confirmRemoveEntryButton"_s);
        QVERIFY(yes);
        clickItem(w, yes);
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        QVERIFY(!withText(w, u"First"_s));
    }

    // 6: F2 or a double click opens the editor in place; Enter saves the new words, Esc cancels without a write.
    void edit_in_place_saves_and_escapes()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Take out the bins"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();

        // F2 on the row opens the editor
        QQuickItem *row = steady(w, u"entryRow-"_s + id);
        QVERIFY2(row, "no entry row");
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_F2);
        QVERIFY2(waitFor([&] { return shown(w, u"entryEditor"_s) != nullptr || shown(w, u"editEntryField"_s) != nullptr; }, 3000), "F2 did not open the editor");
        QQuickItem *field = steady(w, u"editEntryField"_s);
        QVERIFY2(field, "no text field in the editor");
        QCOMPARE(field->property("text").toString(), u"Take out the bins"_s);
        // replace the words and save with Enter
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        for (const QChar c : u"Take the recycling out"_s)
            QTest::keyClick(w, c.toLatin1());
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return patchBodies(u"/entries/" + id).size() == 1; }, 8000), "editing did not save");
        const QJsonObject body = patchBodies(u"/entries/" + id).first().toObject();
        QCOMPARE(body.value(u"text"_s).toString(), u"Take the recycling out"_s);
        QVERIFY2(!body.contains(u"status"_s) && !body.contains(u"category"_s),
                 qPrintable(QString::fromUtf8(QJsonDocument(body).toJson(QJsonDocument::Compact))));
        QCOMPARE(objNamed(w, u"listsEngine"_s)->property("entries").toList()
                     .first().toMap().value(u"text"_s).toString(), u"Take the recycling out"_s);

        // Esc cancels: change the words, cancel, and nothing is written
        clickItem(w, steady(w, u"editEntryButton-"_s + id));
        QVERIFY2(waitFor([&] { return shown(w, u"entryEditor"_s) != nullptr || shown(w, u"editEntryField"_s) != nullptr; }, 3000), "editor did not reopen");
        field = steady(w, u"editEntryField"_s);
        QVERIFY2(field, "no text field");
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        for (const QChar c : u"Discarded words"_s)
            QTest::keyClick(w, c.toLatin1());
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(waitFor([&] { return !shown(w, u"entryEditor"_s) && !shown(w, u"editEntryField"_s); }, 8000), "Esc did not close the editor");
        QTest::qWait(400);
        QCOMPARE(patchBodies(u"/entries/" + id).size(), 1);
        QCOMPARE(objNamed(w, u"listsEngine"_s)->property("entries").toList()
                     .first().toMap().value(u"text"_s).toString(), u"Take the recycling out"_s);
    }

    // Click the entry's status chip, pick `want`, and wait until the controller was sent it.
    void setStatus(QQuickWindow *w, const QString &entryId, const QString &want)
    {
        const QQuickItem *chip = steady(w, u"statusChip-"_s + entryId);
        QVERIFY2(chip, "no status chip");
        clickItem(w, const_cast<QQuickItem *>(chip));
        QVERIFY2(waitFor([&] { return shown(w, u"statusMenu-"_s + entryId) != nullptr; }, 8000), "status list did not open");
        QTest::qWait(250);
        // pick the exact item for the wanted status
        const QString wantName = u"statusItem-"_s + entryId + u"-"_s + want;
        QQuickItem *d = nullptr;
        for (QQuickItem *c : allItems(w)) {
            if (c->objectName() == wantName && c->isVisible()) {
                d = c;
                break;
            }
        }
        QVERIFY2(d, "no menu row for the status");
        clickItem(w, d);
        QVERIFY2(waitFor([&] {
            for (const QJsonValue &b : patchBodies(u"/entries/" + entryId)) {
                if (b.toObject().value(u"status"_s).toString() == want)
                    return true;
            }
            return false;
        }, 8000), qPrintable(QString(u"status ") + want + QString(u" was not sent on ") + entryId));
    }

    // 7: picking each status from its menu writes that status to the controller.
    void each_status_is_sent()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Water the plants"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        // four statuses in an order where every step is a change, so each is written
        QString current = u"new"_s;
        for (const QString &want : {u"seen"_s, u"actioned"_s, u"discuss"_s, u"new"_s}) {
            QVERIFY2(want != current, "the test must change the status each time");
            setStatus(w, id, want);
            current = want;
            // the row shows the new word before the next step
            QVERIFY2(waitFor([&] {
                const QQuickItem *c = steady(w, u"statusChip-"_s + id);
                return c && c->property("text").toString().contains(want);
            }, 8000), qPrintable(QString(u"the row did not show ") + want));
        }
    }

    // 8: the original is shown only when the words differ; the same words show no "Show original".
    void original_text_shows_only_when_different()
    {
        addLists({u"Notes"_s});
        addEditedEntry(u"Notes"_s, u"Buy milk"_s, u"Buy oat milk"_s);
        addEntries(u"Notes"_s, {u"Plain line"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 8000));
        const QString edited = shownIds(w, u"entryRow-"_s).first();
        // the edited one offers the original and shows it when asked
        QVERIFY2(shown(w, u"originalButton-"_s + edited), "an edited entry does not offer its original");
        clickItem(w, steady(w, u"originalButton-"_s + edited));
        QVERIFY2(waitFor([&] { return withText(w, u"Buy oat milk"_s) != nullptr; }, 8000), "the original was not shown");
        QVERIFY(withText(w, u"Buy oat milk"_s));
        // the untouched one does not offer it
        const QString plain = shownIds(w, u"entryRow-"_s).last();
        QCOMPARE(shown(w, u"originalButton-"_s + plain), nullptr);
        QVERIFY(!shown(w, u"originalText-"_s + plain));
    }

    // 9: F2 or a double click on a list renames it, and Enter writes the new name.
    void rename_a_list()
    {
        addLists({u"Work"_s, u"Home"_s});
        addEntries(u"Work"_s, {u"Report"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"listRow-"_s).size() == 2; }, 8000));
        QQuickItem *row = steady(w, u"listRow-lst-0001"_s);
        QVERIFY2(row, "no list row");
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_F2);
        QVERIFY2(waitFor([&] { return shown(w, u"listEditor"_s) != nullptr || shown(w, u"editListField"_s) != nullptr; }, 3000), "F2 did not open the rename editor");
        QQuickItem *field = steady(w, u"editListField"_s);
        QVERIFY2(field, "no name field in the rename editor");
        QCOMPARE(field->property("text").toString(), u"Work"_s);
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        for (const QChar c : u"Jobs"_s)
            QTest::keyClick(w, c.toLatin1());
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return patchBodies("/lists/lst-0001").size() == 1; }, 8000), "renaming did not save");
        const QJsonObject body = patchBodies("/lists/lst-0001").first().toObject();
        QCOMPARE(body.value(u"title"_s).toString(), u"Jobs"_s);
        QVERIFY(withText(w, u"Jobs"_s));
        // Esc cancels without a write
        row = steady(w, u"listRow-lst-0001"_s);
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_F2);
        QVERIFY2(waitFor([&] { return shown(w, u"listEditor"_s) != nullptr || shown(w, u"editListField"_s) != nullptr; }, 3000), "rename editor did not reopen");
        field = steady(w, u"editListField"_s);
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        for (const QChar c : u"Nope"_s)
            QTest::keyClick(w, c.toLatin1());
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(waitFor([&] { return !shown(w, u"listEditor"_s) && !shown(w, u"editListField"_s); }, 8000), "Esc did not close the rename editor");
        QTest::qWait(400);
        QCOMPARE(patchBodies("/lists/lst-0001").size(), 1);
        QVERIFY(withText(w, u"Jobs"_s));
    }



    // A: one move sends one reorder body for the whole list, with the moved entry next.


    // A: one move sends one reorder body for the whole list, with the moved entry next.
    void reorder_sends_one_body()
    {
        addLists({u"Queue"_s});
        addEntries(u"Queue"_s, {u"First"_s, u"Second"_s, u"Third"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));

        QCOMPARE(engineOrder(w).size(), 3);
        moveAltDown(w, u"ent-0001"_s);
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000),
                 "no single reorder request");
        const QJsonArray bodies = postBodies(u"/entries/reorder"_s);
        QCOMPARE(bodies.size(), 1);
        const QJsonArray sent = bodies.first().toObject().value(u"entries"_s).toArray();
        QCOMPARE(sent.size(), 3);   // one body, the whole list
        // the moved entry went down one place, and the positions run 0..2
        QCOMPARE(sent.at(0).toObject().value(u"id"_s).toString(), u"ent-0002"_s);
        QCOMPARE(sent.at(1).toObject().value(u"id"_s).toString(), u"ent-0001"_s);
        QCOMPARE(sent.at(2).toObject().value(u"id"_s).toString(), u"ent-0003"_s);
        for (int i = 0; i < sent.size(); ++i)
            QCOMPARE(sent.at(i).toObject().value(u"position"_s).toInt(), i);
        // the engine order follows the answer
        QVERIFY2(waitFor([&] { return engineOrder(w) == (QStringList{u"ent-0002"_s, u"ent-0001"_s, u"ent-0003"_s}); }, 8000),
                 "the engine did not take the new order");
    }

    // B: a refused reorder rolls the order back and says so in plain words.
    void a_refused_reorder_rolls_back()
    {
        addLists({u"Queue"_s});
        addEntries(u"Queue"_s, {u"First"_s, u"Second"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 2; }, 8000));
        const QStringList before = engineOrder(w);
        QCOMPARE(before.size(), 2);

        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 400}, {u"error"_s, QStringLiteral("injected")},
                                                    {u"method"_s, u"POST"_s}, {u"path"_s, u"/entries/reorder"_s}}}});
        moveAltDown(w, u"ent-0001"_s);
        QVERIFY2(waitFor([&] { return shown(w, u"listsActionError"_s) != nullptr; }, 8000), "no refusal message");
        const QString t = shown(w, u"listsActionError"_s)->property("text").toString();
        QVERIFY2(!t.isEmpty() && !t.contains(u'{'), qPrintable(t));
        QCOMPARE(engineOrder(w), before);   // the order is as it was
        QCOMPARE(postBodies(u"/entries/reorder"_s).size(), 1);   // the refused request was sent, and only that one move
        // the next move still works once the controller is good again
        listsControl({{u"fail_next"_s, QJsonObject{}}});
        moveAltDown(w, u"ent-0001"_s);
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 2; }, 8000), "the next move did not send");
    }

    // C: the move is announced with the new place.
    void keyboard_reorder_announces_the_place()
    {
        addLists({u"Queue"_s});
        addEntries(u"Queue"_s, {u"First"_s, u"Second"_s, u"Third"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));
        moveAltDown(w, u"ent-0001"_s);
        QVERIFY2(waitFor([&] { return !objNamed(w, u"listsEngine"_s)->property("moveAnnouncement").toString().isEmpty(); }, 8000),
                 "no move announcement");
        const QString words = objNamed(w, u"listsEngine"_s)->property("moveAnnouncement").toString();
        QVERIFY2(words.contains(u"Second"_s) || words.contains(u"2 of 3"_s), qPrintable(words));
        QVERIFY2(words.contains(u"ent-0001"_s) || words.contains(u"First"_s), qPrintable(words));
        // and it is shown on the page
        QVERIFY2(!shown(w, u"listsMoveAnnouncement"_s), "moveAnnouncement should be screen-reader only");
    }

    // D: with done hidden, moving still keeps the hidden entries in their stored place and sends them.
    void hidden_entries_keep_their_place()
    {
        addLists({u"Queue"_s});
        addEntries(u"Queue"_s, {u"One"_s, u"Two"_s, u"Three"_s}, false);
        addEntries(u"Queue"_s, {u"Done one"_s}, true);   // the fourth entry, done
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(entriesReady(w));
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 4; }, 8000));
        // hide done
        QMetaObject::invokeMethod(objNamed(w, u"listsEngine"_s), "setHideDone", Q_ARG(bool, true));
        QVERIFY2(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000), "done entries were not hidden");
        // move the first visible entry down: it goes past the hidden one but the hidden one keeps its place
        moveAltDown(w, shownIds(w, u"entryRow-"_s).first());
        QVERIFY2(waitFor([&] { return postBodies(u"/entries/reorder"_s).size() == 1; }, 8000), "no reorder request");
        const QJsonArray sent = postBodies(u"/entries/reorder"_s).first().toObject().value(u"entries"_s).toArray();
        QCOMPARE(sent.size(), 4);   // the whole list, hidden entries included
        bool sawHidden = false;
        for (const QJsonValue &v : sent) {
            const QJsonObject o = v.toObject();
            if (o.value(u"id"_s).toString() == u"ent-0004"_s)   // the done entry
                sawHidden = true;
        }
        QVERIFY2(sawHidden, "the hidden entry was dropped from the reorder body");
        // the move is in the full order, hidden entry still last, and the first visible entry moved down
        QCOMPARE(sent.at(0).toObject().value(u"id"_s).toString(), u"ent-0002"_s);
        QCOMPARE(sent.at(1).toObject().value(u"id"_s).toString(), u"ent-0001"_s);
        QCOMPARE(sent.at(3).toObject().value(u"id"_s).toString(), u"ent-0004"_s);
        for (int i = 0; i < sent.size(); ++i)
            QCOMPARE(sent.at(i).toObject().value(u"position"_s).toInt(), i);
    }
};

QTEST_MAIN(TstProjectsLists)
#include "tst_projects_lists.moc"

// SPDX-License-Identifier: AGPL-3.0-or-later
// The Lists tab, editing: only the fields that changed are written, a typed category is the one that is saved,
// "No category" clears it, a cancelled status is forgotten, a blank text cannot be saved, one editor stays open
// across a refresh, a refusal puts the fields back, a late lists answer does not undo a rename, Enter opens the
// editor, and a phone can rename and edit. Loaded offscreen against lists/tests/fake_lists.py.
// With TAOS_LISTS_SHOTS=<dir> some steps are also saved as pictures.
#include <QAccessible>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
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

bool listsQmlWarning(const QString &file, const QString &m)
{
    const bool fromQml = file.endsWith(u".qml"_s) || m.contains(u".qml"_s) || m.contains(u"qrc:"_s);
    const bool lists = file.contains(u"lists/"_s) || m.contains(u"lists/"_s);
    return fromQml && lists;
}

void listsHandler(QtMsgType t, const QMessageLogContext &c, const QString &m)
{
    const QString file = c.file ? QString::fromUtf8(c.file) : QString();
    if (m.contains(u"Unable to assign"_s) || m.contains(u"no glyph named"_s)
        || ((t == QtWarningMsg || t == QtCriticalMsg) && listsQmlWarning(file, m)))
        g_warnings << (file.isEmpty() ? m : file + u": "_s + m);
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
        if (i->objectName() == name && i->isVisible() && i->width() > 0)
            return i;
    return nullptr;
}

QStringList shownIds(QQuickWindow *w, const QString &prefix)
{
    QList<QQuickItem *> rows;
    for (QQuickItem *i : allItems(w))
        if (i->objectName().startsWith(prefix) && i->isVisible() && i->height() > 0 && i->width() > 0)
            rows.append(i);
    std::sort(rows.begin(), rows.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene({0, 0}).y() < b->mapToScene({0, 0}).y(); });
    QStringList out;
    for (QQuickItem *r : rows)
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

bool underNamed(QQuickItem *i, const QString &name)
{
    for (QQuickItem *p = i; p; p = p->parentItem())
        if (p->objectName() == name)
            return true;
    return false;
}

// The lists page and a menu above it. A popup that sticks out counts. The phone's tab pills scroll
// sideways on purpose, and a touch target draws nothing, so neither counts.
QStringList pastRightEdge(QQuickWindow *w)
{
    QStringList out;
    for (QQuickItem *i : allItems(w)) {
        if (!i->isVisible() || i->width() <= 0 || i->height() <= 0
            || QByteArray(i->metaObject()->className()).startsWith("TouchTarget"))
            continue;
        if (underNamed(i, u"tabPills"_s) || underNamed(i, u"tabStrip"_s))
            continue;
        const QRectF r = i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
        if (r.right() > w->width() + 1)
            out << u"%1 right %2"_s.arg(i->objectName().isEmpty() ? QString::fromLatin1(i->metaObject()->className()) : i->objectName()).arg(r.right());
    }
    return out;
}

bool nearFloor(QQuickWindow *w, QQuickItem *popup)
{
    if (!popup || popup->height() < 80)
        return false;
    const QRectF r = popup->mapRectToScene(QRectF(0, 0, popup->width(), popup->height()));
    return r.width() >= w->width() - 2 && r.left() <= 1 && r.bottom() >= w->height() - 16;
}
} // namespace

class TstProjectsListsEdit : public QObject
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
    int countReqs(const QString &method, const QString &pathEnd = {})
    {
        int n = 0;
        for (const QJsonValue &v : listReqs()) {
            const QJsonObject o = v.toObject();
            const QString p = o.value(u"path"_s).toString();
            if (o.value(u"method"_s).toString() == method && (pathEnd.isEmpty() || p.endsWith(pathEnd)))
                ++n;
        }
        return n;
    }
    void addLists(const QStringList &titles)
    {
        QJsonArray a;
        for (const QString &t : titles)
            a << QJsonObject{{u"title"_s, t}, {u"project_id"_s, u"prj-taos"_s}};
        listsControl({{u"add_lists"_s, a}});
    }
    void addEntries(const QString &list, const QStringList &texts)
    {
        QJsonArray a;
        for (const QString &t : texts)
            a << QJsonObject{{u"list"_s, list}, {u"text"_s, t}};
        listsControl({{u"add_entries"_s, a}});
    }
    void addRich(const QString &list, const QString &text, const QString &category, const QString &status = u"new"_s)
    {
        QJsonObject row{{u"list"_s, list}, {u"text"_s, text}, {u"status"_s, status}};
        if (!category.isEmpty())
            row.insert(u"category"_s, category);
        listsControl({{u"add_entries"_s, QJsonArray{row}}});
    }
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
    QString entryValue(QQuickWindow *w, const QString &key)
    {
        QObject *e = objNamed(w, u"listsEngine"_s);
        if (!e || e->property("entries").toList().isEmpty())
            return {};
        return e->property("entries").toList().first().toMap().value(key).toString();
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
    QQuickWindow *openReady(int width = 1280, int height = 820)
    {
        QQuickWindow *w = openApp(width, height);
        if (!w || !waitFor([&] { QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s); return reg && reg->property("ids").toStringList().contains(u"lists"_s); }, 8000))
            return nullptr;
        pick(w, u"lists"_s);
        if (!waitFor([&] { auto *p = pageOf(w); return p && p->isVisible() && objNamed(w, u"listsEngine"_s); }, 8000))
            return nullptr;
        QObject *eng = objNamed(w, u"listsEngine"_s);
        if (!eng || !waitFor([&] { return eng->property("state").toString() == u"ready"_s && eng->property("entriesState").toString() == u"ready"_s; }, 8000))
            return nullptr;
        return w;
    }
    void typeLatin(QQuickWindow *w, const QString &text)
    {
        for (const QChar c : text)
            QTest::keyClick(w, c == u' ' ? Qt::Key_Space : c.toLatin1());
    }
    bool openEditor(QQuickWindow *w, const QString &id)
    {
        QQuickItem *row = steady(w, u"entryRow-"_s + id);
        if (!row)
            return false;
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_F2);
        return waitFor([&] { return shown(w, u"editEntryField"_s) != nullptr; }, 3000);
    }
    bool clickNamed(QQuickWindow *w, const QString &name)
    {
        QQuickItem *item = nullptr;
        if (!waitFor([&] { item = shown(w, name); return item != nullptr; }, 8000))
            return false;
        QTest::qWait(80);
        item = steady(w, name);
        if (!item)
            return false;
        clickItem(w, item);
        return true;
    }
    // Open a combo in the editor and pick the row whose text is exactly `word`.
    bool pickComboWord(QQuickWindow *w, const QString &comboName, const QString &word)
    {
        if (!clickNamed(w, comboName))
            return false;
        QQuickItem *row = nullptr;
        if (!waitFor([&] {
                for (QQuickItem *i : allItems(w)) {
                    if (i->isVisible() && i->property("text").toString() == word && i->objectName() != comboName) {
                        row = i;
                        return true;
                    }
                }
                return false;
            }, 3000))
            return false;
        clickItem(w, row);
        return true;
    }
    void snap(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_LISTS_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(500);
        w->grabWindow().save(dir + u'/' + name + u".png"_s);
    }
    void closeByEscape(QQuickWindow *w, const QString &popupName)
    {
        for (int i = 0; i < 4 && shown(w, popupName); ++i)
            QTest::keyClick(w, Qt::Key_Escape);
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

    void a_typed_category_is_saved()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(openEditor(w, id), "editor did not open");
        QQuickItem *cat = steady(w, u"editCategoryField"_s);
        QVERIFY2(cat, "no category field");
        cat->forceActiveFocus();
        typeLatin(w, u"Garden"_s);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return patchBodies(u"/entries/" + id).size() == 1; }, 8000), "category was not saved");
        const QJsonObject body = patchBodies(u"/entries/" + id).first().toObject();
        QCOMPARE(body.value(u"category"_s).toString(), u"Garden"_s);
        QVERIFY2(!body.contains(u"text"_s) && !body.contains(u"status"_s),
                 qPrintable(QString::fromUtf8(QJsonDocument(body).toJson(QJsonDocument::Compact))));
        QCOMPARE(entryValue(w, u"category"_s), u"Garden"_s);
    }

    void no_category_sends_an_empty_text()
    {
        addLists({u"Chores"_s});
        addRich(u"Chores"_s, u"Sweep the step"_s, u"Kitchen"_s);
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(clickNamed(w, u"categoryChip-"_s + id), "no category chip");
        QVERIFY2(clickNamed(w, u"categoryItem-"_s + id + u"-none"_s), "no clear row");
        QVERIFY2(waitFor([&] { return patchBodies(u"/entries/" + id).size() == 1; }, 8000), "clear was not sent");
        const QJsonObject body = patchBodies(u"/entries/" + id).first().toObject();
        QVERIFY2(body.contains(u"category"_s), qPrintable(QString::fromUtf8(QJsonDocument(body).toJson(QJsonDocument::Compact))));
        // null means "do not change", so it must be a real empty text
        QVERIFY2(body.value(u"category"_s).isString(), "category was sent as null");
        QCOMPARE(body.value(u"category"_s).toString(), QString());
        QVERIFY(!body.contains(u"text"_s) && !body.contains(u"status"_s));
        QVERIFY2(body.value(u"category"_s).toString() != u"No category"_s, "the words were stored");
        QCOMPARE(entryValue(w, u"category"_s), QString());
    }

    void a_status_choice_sends_only_the_status()
    {
        addLists({u"Chores"_s});
        addRich(u"Chores"_s, u"Sweep the step"_s, u"Kitchen"_s);
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(clickNamed(w, u"statusChip-"_s + id), "no status chip");
        QVERIFY2(waitFor([&] { return shown(w, u"statusMenu-"_s + id) != nullptr; }, 3000), "status menu did not open");
        QVERIFY2(clickNamed(w, u"statusItem-"_s + id + u"-seen"_s), "no seen row");
        QVERIFY2(waitFor([&] { return patchBodies(u"/entries/" + id).size() == 1; }, 8000), "status was not sent");
        const QJsonObject body = patchBodies(u"/entries/" + id).first().toObject();
        QCOMPARE(body.value(u"status"_s).toString(), u"seen"_s);
        QVERIFY2(!body.contains(u"text"_s) && !body.contains(u"category"_s),
                 qPrintable(QString::fromUtf8(QJsonDocument(body).toJson(QJsonDocument::Compact))));
        QCOMPARE(entryValue(w, u"text"_s), u"Sweep the step"_s);
        QCOMPARE(entryValue(w, u"category"_s), u"Kitchen"_s);
    }

    void a_cancelled_status_is_forgotten()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(openEditor(w, id), "editor did not open");
        QVERIFY2(pickComboWord(w, u"editStatusCombo"_s, u"seen"_s), "could not choose seen");
        closeByEscape(w, u"entryEditor"_s);
        QVERIFY2(waitFor([&] { return !shown(w, u"entryEditor"_s); }, 3000), "Esc did not close the editor");
        QVERIFY2(openEditor(w, id), "editor did not reopen");
        QQuickItem *field = steady(w, u"editEntryField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return !shown(w, u"entryEditor"_s); }, 3000));
        QTest::qWait(400);
        for (const QJsonValue &b : patchBodies(u"/entries/" + id))
            QVERIFY2(b.toObject().value(u"status"_s).toString() != u"seen"_s, "the cancelled status was saved");
        QCOMPARE(entryValue(w, u"status"_s), u"new"_s);
    }

    void blank_text_cannot_be_saved()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(openEditor(w, id), "editor did not open");
        QQuickItem *field = steady(w, u"editEntryField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        QTest::keyClick(w, Qt::Key_Backspace);
        QQuickItem *save = shown(w, u"editSaveButton"_s);
        QVERIFY2(save, "no save button");
        QVERIFY2(waitFor([&] { return !save->isEnabled(); }, 2000), "Save stayed on for a blank text");
        QTest::keyClick(w, Qt::Key_Return);
        QTest::qWait(250);
        QVERIFY2(shown(w, u"entryEditor"_s), "the editor closed on a blank text");
        QCOMPARE(patchBodies(u"/entries/" + id).size(), 0);
        QCOMPARE(entryValue(w, u"text"_s), u"Sweep the step"_s);
    }

    void an_open_editor_survives_a_refresh()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(openEditor(w, id), "editor did not open");
        QQuickItem *field = steady(w, u"editEntryField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_End);
        typeLatin(w, u" please"_s);
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY2(waitFor([&] {
            QQuickItem *f = shown(w, u"editEntryField"_s);
            return f && f->property("text").toString() == u"Sweep the step please"_s;
        }, 8000), "the editor lost what was typed");
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return patchBodies(u"/entries/" + id).size() == 1; }, 8000), "the kept text was not saved");
        QCOMPARE(patchBodies(u"/entries/" + id).first().toObject().value(u"text"_s).toString(), u"Sweep the step please"_s);
    }

    void a_refused_edit_puts_every_field_back()
    {
        addLists({u"Chores"_s});
        addRich(u"Chores"_s, u"Sweep the step"_s, u"Kitchen"_s);
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QVERIFY2(openEditor(w, id), "editor did not open");
        QQuickItem *field = steady(w, u"editEntryField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        typeLatin(w, u"Mop the hall"_s);
        QQuickItem *cat = steady(w, u"editCategoryField"_s);
        QVERIFY(cat);
        cat->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        typeLatin(w, u"Garden"_s);
        QVERIFY2(pickComboWord(w, u"editStatusCombo"_s, u"seen"_s), "could not choose seen");
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"PATCH"_s}}}});
        QVERIFY2(clickNamed(w, u"editSaveButton"_s), "no save");
        QVERIFY2(waitFor([&] { return entryValue(w, u"text"_s) == u"Sweep the step"_s && entryValue(w, u"status"_s) == u"new"_s && entryValue(w, u"category"_s) == u"Kitchen"_s; }, 8000),
                 "the refusal did not put every field back");
        QQuickItem *msg = shown(w, u"listsActionError"_s);
        QVERIFY2(msg, "no message after the refusal");
        const QString t = msg->property("text").toString();
        QVERIFY2(!t.isEmpty() && !t.contains(u"boom"_s) && !t.contains(u'{'), qPrintable(t));
    }

    void a_refused_rename_puts_the_name_back()
    {
        addLists({u"Work"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QQuickItem *row = steady(w, u"listRow-lst-0001"_s);
        QVERIFY(row);
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_F2);
        QVERIFY2(waitFor([&] { return shown(w, u"editListField"_s) != nullptr; }, 3000), "rename did not open");
        QQuickItem *field = steady(w, u"editListField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        typeLatin(w, u"Jobs"_s);
        listsControl({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"PATCH"_s}}}});
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return withText(w, u"Work"_s) != nullptr && withText(w, u"Jobs"_s) == nullptr; }, 8000), "the old name did not come back");
        QQuickItem *msg = shown(w, u"listsActionError"_s);
        QVERIFY2(msg, "no message after the refusal");
        const QString t = msg->property("text").toString();
        QVERIFY2(!t.isEmpty() && !t.contains(u"boom"_s) && !t.contains(u'{'), qPrintable(t));
    }

    void a_late_lists_answer_does_not_undo_a_rename()
    {
        addLists({u"Work"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        listsControl({{u"hold_lists_ms"_s, 2000}});
        const int before = countReqs(u"GET"_s, u"/lists"_s);
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY2(waitFor([&] { return countReqs(u"GET"_s, u"/lists"_s) > before; }, 8000), "refresh did not ask");
        QQuickItem *row = steady(w, u"listRow-lst-0001"_s);
        QVERIFY(row);
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_F2);
        QVERIFY2(waitFor([&] { return shown(w, u"editListField"_s) != nullptr; }, 3000), "rename did not open");
        QQuickItem *field = steady(w, u"editListField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        typeLatin(w, u"Jobs"_s);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return withText(w, u"Jobs"_s) != nullptr; }, 8000), "the new name did not show");
        QTest::qWait(2500);
        QVERIFY2(withText(w, u"Jobs"_s), "the new name disappeared");
        QVERIFY2(!withText(w, u"Work"_s), "a late lists answer put the old name back");
    }

    // A refresh asked while the change is still on its way is answered with the old words.
    void a_refresh_does_not_undo_an_edit_on_its_way()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        listsControl({{u"hold_write_ms"_s, 2000}});
        QVERIFY(QMetaObject::invokeMethod(objNamed(w, u"listsEngine"_s), "setEntry", Q_ARG(QString, id),
                                          Q_ARG(QVariantMap, (QVariantMap{{u"text"_s, u"Mop the hall"_s}}))));
        const int before = countReqs(u"GET"_s, u"/entries"_s);
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY2(waitFor([&] { return countReqs(u"GET"_s, u"/entries"_s) > before; }, 1500), "refresh did not ask");
        QVERIFY2(!waitFor([&] { return entryValue(w, u"text"_s) != u"Mop the hall"_s; }, 3500), "the old text came back");
        QCOMPARE(patchBodies(u"/entries/" + id).size(), 1);
    }

    void a_refresh_does_not_undo_a_rename_on_its_way()
    {
        addLists({u"Work"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        listsControl({{u"hold_write_ms"_s, 2000}});
        QObject *engine = objNamed(w, u"listsEngine"_s);
        QVERIFY(QMetaObject::invokeMethod(engine, "renameList", Q_ARG(QString, u"lst-0001"_s), Q_ARG(QString, u"Jobs"_s)));
        const int before = countReqs(u"GET"_s, u"/lists"_s);
        QTest::keyClick(w, Qt::Key_F5);
        QVERIFY2(waitFor([&] { return countReqs(u"GET"_s, u"/lists"_s) > before; }, 1500), "refresh did not ask");
        const auto title = [&] { return engine->property("lists").toList().first().toMap().value(u"title"_s).toString(); };
        QVERIFY2(!waitFor([&] { return title() != u"Jobs"_s; }, 3500), "the old name came back");
    }

    // Two quick changes: the refusal of the first must not take away the second.
    void a_late_refusal_leaves_a_newer_edit_alone()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QObject *engine = objNamed(w, u"listsEngine"_s);
        const auto edit = [&](const QString &text) {
            return QMetaObject::invokeMethod(engine, "setEntry", Q_ARG(QString, id), Q_ARG(QVariantMap, (QVariantMap{{u"text"_s, text}})));
        };
        listsControl({{u"hold_write_ms"_s, 1200}, {u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"method"_s, u"PATCH"_s}}}});
        QVERIFY(edit(u"First"_s));
        QVERIFY(waitFor([&] { return patchBodies(u"/entries/" + id).size() == 1; }, 3000));
        listsControl({{u"hold_write_ms"_s, 0}});
        QVERIFY(edit(u"Second"_s));
        QVERIFY2(waitFor([&] { return !engine->property("actionError").toString().isEmpty(); }, 5000), "the refusal was not told");
        QCOMPARE(entryValue(w, u"text"_s), u"Second"_s);
    }

    void enter_opens_the_editor()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep the step"_s});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QQuickItem *row = steady(w, u"entryRow-"_s + id);
        QVERIFY(row);
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(waitFor([&] { return shown(w, u"entryEditor"_s) != nullptr; }, 3000), "Return did not open the editor");
        closeByEscape(w, u"entryEditor"_s);
        QVERIFY(waitFor([&] { return !shown(w, u"entryEditor"_s); }, 3000));
        row = steady(w, u"entryRow-"_s + id);
        QVERIFY(row);
        row->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Enter);
        QVERIFY2(waitFor([&] { return shown(w, u"entryEditor"_s) != nullptr; }, 3000), "Enter did not open the editor");
    }

    void a_phone_renames_and_edits()
    {
        addLists({u"Chores"_s});
        addEntries(u"Chores"_s, {u"Sweep"_s});
        QQuickWindow *w = openReady(390, 844);
        QVERIFY2(w, "lists tab did not open");
        QVERIFY2(clickNamed(w, u"listRow-lst-0001"_s), "could not open the list");
        QVERIFY(waitFor([&] { return shown(w, u"quickAddField"_s) != nullptr; }, 8000));
        QQuickItem *rename = steady(w, u"renameListButton"_s);
        QVERIFY2(rename, "no rename button");
        QVERIFY(rename->width() >= 44 && rename->height() >= 44);
        clickItem(w, rename);
        QQuickItem *sheet = nullptr;
        QVERIFY2(waitFor([&] { sheet = shown(w, u"listEditor"_s); return nearFloor(w, sheet); }, 8000), "rename is not a bottom sheet");
        for (const QString &name : {u"editListField"_s, u"editSaveButton"_s, u"editCancelButton"_s}) {
            QQuickItem *item = shown(w, name);
            QVERIFY2(item && item->height() >= 44, qPrintable(name));
        }
        snap(w, u"phone-rename"_s);
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !shown(w, u"listEditor"_s); }, 3000));
        QVERIFY2(shown(w, u"quickAddField"_s), "Esc left the list");
        QVERIFY2(!shown(w, u"listsRail"_s), "Esc went back to the rail");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 1; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QQuickItem *edit = steady(w, u"editEntryButton-"_s + id);
        QVERIFY2(edit, "no edit button");
        QVERIFY(edit->width() >= 44 && edit->height() >= 44);
        clickItem(w, edit);
        QVERIFY2(waitFor([&] { return nearFloor(w, shown(w, u"entryEditor"_s)); }, 8000), "the editor is not a bottom sheet");
        for (const QString &name : {u"editEntryField"_s, u"editSaveButton"_s, u"editCancelButton"_s}) {
            QQuickItem *item = shown(w, name);
            QVERIFY2(item && item->height() >= 44, qPrintable(name));
        }
        snap(w, u"phone-editor"_s);
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !shown(w, u"entryEditor"_s); }, 3000));
        QVERIFY2(clickNamed(w, u"statusChip-"_s + id), "no status chip");
        QQuickItem *statusRow = nullptr;
        QVERIFY2(waitFor([&] { statusRow = shown(w, u"statusItem-"_s + id + u"-seen"_s); return statusRow && statusRow->height() >= 44; }, 8000),
                 "status row is under 44 px");
        snap(w, u"phone-status-menu"_s);
        QStringList over;
        int calm = 0;
        waitFor([&] {
            over = pastRightEdge(w);
            calm = over.isEmpty() ? calm + 1 : 0;
            QTest::qWait(150);
            return calm >= 2;
        }, 6000);
        QVERIFY2(pastRightEdge(w).isEmpty(), qPrintable(over.join(u", "_s)));
    }

    void no_warnings()
    {
        addLists({u"Chores"_s});
        addRich(u"Chores"_s, u"Sweep the step"_s, u"Kitchen"_s);
        addRich(u"Chores"_s, u"Ask the neighbours whether they can water the plants on the balcony in the second week of August, and hand over the spare key the evening before"_s, u"Garden"_s, u"discuss"_s);
        addRich(u"Chores"_s, u"Buy paint"_s, {}, u"actioned"_s);
        QQuickWindow *w = openReady();
        QVERIFY2(w, "lists tab did not open");
        QVERIFY(waitFor([&] { return shownIds(w, u"entryRow-"_s).size() == 3; }, 8000));
        const QString id = shownIds(w, u"entryRow-"_s).first();
        QTest::mouseMove(w, centre(shown(w, u"entryRow-"_s + shownIds(w, u"entryRow-"_s).at(1))));
        snap(w, u"desk-hover"_s);
        QVERIFY2(openEditor(w, id), "editor did not open");
        snap(w, u"desk-editor"_s);
        closeByEscape(w, u"entryEditor"_s);
        QVERIFY2(clickNamed(w, u"statusChip-"_s + id), "no status chip");
        QVERIFY(waitFor([&] { return shown(w, u"statusMenu-"_s + id) != nullptr; }, 3000));
        snap(w, u"desk-status-menu"_s);
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(clickNamed(w, u"categoryChip-"_s + id), "no category chip");
        QVERIFY(waitFor([&] { return shown(w, u"categoryMenu-"_s + id) != nullptr; }, 3000));
        QTest::keyClick(w, Qt::Key_Escape);
        w->resize(390, 844);
        QTest::qWait(400);
        QVERIFY2(clickNamed(w, u"listRow-lst-0001"_s), "could not open the list");
        QTest::qWait(400);
        snap(w, u"phone-list"_s);
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n')));
    }
};

QTEST_MAIN(TstProjectsListsEdit)
#include "tst_projects_lists_edit.moc"

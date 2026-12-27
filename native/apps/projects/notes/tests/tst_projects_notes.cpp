// SPDX-License-Identifier: AGPL-3.0-or-later
// The Notes tab of the Projects app, loaded in an offscreen engine against the fake controller
// (tests/fake_notes.py mirrors routes/project_notes.py): notes list by last change, create, delete
// with confirmation and a final warning, raw HTML rendered as text, and late answers dropped.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QAccessible>
#include <QQmlEngine>
#include <QQuickTextDocument>
#include <QTextBlock>
#include <QTextDocument>
#include <QTextFragment>
#include <QQuickWindow>
#include <QTemporaryDir>
#include <algorithm>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
QStringList g_notesWarnings;
QtMessageHandler g_prevHandler = nullptr;
void notesHandler(QtMsgType t, const QMessageLogContext &c, const QString &m)
{
    if (m.contains(u"Unable to assign [undefined]"_s) || m.contains(u"no glyph named"_s)
        || ((t == QtWarningMsg || t == QtCriticalMsg) && m.contains(u"notes/"_s)))
        g_notesWarnings << m;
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
// The tab page is a Loader's item that the window does not hold among its QObject children, so the page is found
// on screen and the engine as a QObject child of the page.
QObject *objNamed(QQuickWindow *w, const QString &name)
{
    QQuickItem *t = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"notesTab"_s; });
    if (!t)
        return nullptr;
    return t->objectName() == name ? t : t->findChild<QObject *>(name, Qt::FindChildrenRecursively);
}
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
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
QQuickItem *withTextIn(QQuickItem *root, const QString &text)
{
    return findItem(root, [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString().contains(text); });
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
QStringList noteIds(QQuickWindow *w)
{
    QObject *e = objNamed(w, u"notesEngine"_s);
    QStringList out;
    if (!e)
        return out;
    const QVariantList rows = e->property("notes").toList();
    for (const QVariant &v : rows)
        out << v.toMap().value(u"id"_s).toString();
    return out;
}
// every text and accessible name and description under the window, hidden items included
bool accessibleHas(QQuickWindow *w, const QString &needle)
{
    QList<QQuickItem *> all = w->contentItem()->findChildren<QQuickItem *>();
    all << w->contentItem();
    for (QQuickItem *i : all) {
        if (i->property("text").toString().contains(needle))
            return true;
        if (QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i)) {
            if (a->text(QAccessible::Name).contains(needle) || a->text(QAccessible::Description).contains(needle))
                return true;
        }
    }
    return false;
}
} // namespace

class TstProjectsNotes : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    int registryReqs()
    {
        int n = 0;
        const QJsonArray reqs = QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"reqs"_s).toArray();
        for (const QJsonValue &v : reqs)
            if (v.toObject().value(u"path"_s).toString() == u"/api/agents/registry"_s)
                ++n;
        return n;
    }
    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonArray noteReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"note_reqs"_s).toArray();
    }
    int countMethod(const QString &method, const QString &pathPart)
    {
        int n = 0;
        for (const QJsonValue &v : noteReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == method && o.value(u"path"_s).toString().contains(pathPart))
                ++n;
        }
        return n;
    }

    QQuickWindow *openTab(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        // switch to notes tab (a phone has no tab strip on this page, so the registry picks it)
        if (!waitFor([&] { QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s); return reg && reg->property("ids").toStringList().contains(u"notes"_s); }, 8000))
            return nullptr;
        pick(w, u"notes"_s);
        if (!waitFor([&] { auto *p = qobject_cast<QQuickItem *>(objNamed(w, u"notesTab"_s)); return p && p->isVisible() && objNamed(w, u"notesEngine"_s); }, 8000))
            return nullptr;
        return w;
    }

    void addNotes(const QJsonArray &notes) { control({{u"notes"_s, QJsonObject{{u"add"_s, notes}}}}); }
    QJsonArray reqsOf(const QString &method, const QString &pathPart)
    {
        QJsonArray out;
        for (const QJsonValue &v : noteReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == method && o.value(u"path"_s).toString().contains(pathPart))
                out << o;
        }
        return out;
    }
    void seedNotes(const QJsonArray &notes)
    {
        control({{u"notes"_s, QJsonObject{{u"seed"_s, true}}}});
        // create notes via fake directly by posting through control-like seeding: use HTTP POST to fake endpoint
        // easier: post through real API the fake serves
        for (const QJsonValue &v : notes) {
            const QJsonObject n = v.toObject();
            const QJsonObject body{{u"title"_s, n.value(u"title"_s).toString()}, {u"body"_s, n.value(u"body"_s).toString()}};
            httpRaw(m_port, "POST", QByteArray("/api/projects/prj-taos/notes"), QJsonDocument(body).toJson(QJsonDocument::Compact));
        }
    }

private Q_SLOTS:
    void initTestCase()
    {
        g_prevHandler = qInstallMessageHandler(notesHandler);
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
        control({{u"notes"_s, QJsonObject{{u"seed"_s, true}}}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }

    void lists_by_last_change()
    {
        addNotes({QJsonObject{{u"title"_s, u"Older"_s}, {u"body"_s, u"old body"_s}, {u"updated_at"_s, 1000}},
                  QJsonObject{{u"title"_s, u"Newer"_s}, {u"body"_s, u"new body"_s}, {u"updated_at"_s, 2000}},
                  QJsonObject{{u"title"_s, u"Oldest"_s}, {u"body"_s, u"oldest body"_s}, {u"updated_at"_s, 500}}});

        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY2(eng, "notes engine missing");
        QVERIFY(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000));
        const QStringList ids = noteIds(w);
        QVERIFY2(ids.size() >= 2, qPrintable(QString::number(ids.size())));
        QCOMPARE(ids, (QStringList{u"note-0002"_s, u"note-0001"_s, u"note-0003"_s})); // last change first
        QVERIFY(withText(w, u"Older"_s));
        QVERIFY(withText(w, u"Newer"_s));
    }

    void create_shows_the_note()
    {
        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY2(eng, "notes engine missing");
        QVERIFY(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000));

        QQuickItem *newBtn = steady(w, u"newNoteButton"_s);
        QVERIFY2(newBtn, "new note button missing");
        clickItem(w, newBtn);

        QQuickItem *titleField = steady(w, u"noteTitleField"_s);
        QQuickItem *bodyField = steady(w, u"noteBodyField"_s);
        QVERIFY2(titleField, "title field missing");
        QVERIFY2(bodyField, "body field missing");
        titleField->setProperty("text", u"My note"_s);
        bodyField->setProperty("text", u"Hello **world**"_s);

        QQuickItem *saveBtn = steady(w, u"saveNoteButton"_s);
        QVERIFY2(saveBtn, "save button missing");
        clickItem(w, saveBtn);

        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/notes"_s) >= 1; }, 8000));
        QVERIFY(waitFor([&] { return withText(w, u"My note"_s) != nullptr; }, 8000));
        QVERIFY(withText(w, u"My note"_s));
    }

    void delete_only_after_confirm_and_says_it_is_final()
    {
        addNotes({QJsonObject{{u"title"_s, u"Delete me"_s}, {u"body"_s, u"bye"_s}}});
        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000));
        QVERIFY(waitFor([&] { return withText(w, u"Delete me"_s) != nullptr; }, 8000));

        // select the note
        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY2(row, "note row missing");
        clickItem(w, row);
        QVERIFY(waitFor([&] { return shown(w, u"deleteNoteButton"_s) != nullptr; }, 8000));

        const int deletesBefore = countMethod(u"DELETE"_s, u"/notes/"_s);
        clickItem(w, steady(w, u"deleteNoteButton"_s));
        // confirmation shown, no delete yet
        QQuickItem *confirm = nullptr;
        QVERIFY2(waitFor([&] { confirm = shown(w, u"confirmDeleteNoteButton"_s); return confirm != nullptr; }, 4000),
                 "confirm button missing");
        QCOMPARE(countMethod(u"DELETE"_s, u"/notes/"_s), deletesBefore);
        QVERIFY2(withText(w, u"cannot be undone"_s) != nullptr, "final warning missing");

        clickItem(w, confirm);
        QVERIFY(waitFor([&] { return countMethod(u"DELETE"_s, u"/notes/"_s) == deletesBefore + 1; }, 8000));
        QVERIFY(waitFor([&] { return !withText(w, u"Delete me"_s); }, 8000));
    }

    void raw_html_is_text()
    {
        addNotes({QJsonObject{{u"title"_s, u"HTML test"_s}, {u"body"_s, u"<b>bold</b> & <img src=x onerror=alert(1)>"_s}}});
        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000));
        QVERIFY(waitFor([&] { return withText(w, u"HTML test"_s) != nullptr; }, 8000));

        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY2(row, "note row missing");
        clickItem(w, row);
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyView"_s) != nullptr; }, 8000));

        QQuickItem *view = shown(w, u"noteBodyView"_s);
        QVERIFY(view);
        const QString rendered = view->property("text").toString();
        // raw HTML must appear as escaped text, not interpreted as tags
        QVERIFY2(rendered.contains(u"&lt;b&gt;"_s), qPrintable(rendered));
        QVERIFY2(!rendered.contains(u"<img"_s), qPrintable(rendered));
        // the text content should be visible
        QVERIFY2(rendered.contains(u"bold"_s), qPrintable(rendered));
    }

    void a_late_answer_is_dropped()
    {
        // seed one initial note
        addNotes({QJsonObject{{u"title"_s, u"First"_s}, {u"body"_s, u"one"_s}}});

        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000));
        QVERIFY(waitFor([&] { return noteIds(w).size() == 1; }, 8000));

        // Hold the next list response, trigger refresh (by switching project away and back) then add a note
        control({{u"notes"_s, QJsonObject{{u"hold_list_ms"_s, 1500}}}});
        // trigger a refresh via the engine
        QMetaObject::invokeMethod(eng, "refresh");
        QTest::qWait(50);
        // while first (slow) list is in flight, add a new note and do a fast refresh
        addNotes({QJsonObject{{u"title"_s, u"Second"_s}, {u"body"_s, u"two"_s}}});
        control({{u"notes"_s, QJsonObject{{u"hold_list_ms"_s, 0}}}});
        QTest::qWait(50);
        QMetaObject::invokeMethod(eng, "refresh");

        // wait for fast refresh to land (2 notes)
        QVERIFY(waitFor([&] { return noteIds(w).size() == 2; }, 8000));
        // wait longer than the held request; count should remain 2 (stale answer dropped)
        QTest::qWait(1800);
        QCOMPARE(noteIds(w).size(), 2);
        QVERIFY(withText(w, u"Second"_s));
    }
    // ---- helpers for the new tests -------------------------------------------------------------------

    static bool pick(QQuickWindow *w, const QString &id)
    {
        QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
        return reg && QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, id));
    }
    static void selectProject(QQuickWindow *w, const QString &id)
    {
        QMetaObject::invokeMethod(w->findChild<QObject *>(u"engine"_s), "selectProject", Q_ARG(QString, id));
    }
    // Every item with this name, shown or not.
    static QList<QQuickItem *> allNamed(QQuickWindow *w, const QString &name)
    {
        return findItems(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
    }
    // The rows of the list as shown, top to bottom.
    static QStringList shownRowTitles(QQuickWindow *w)
    {
        QList<QQuickItem *> rows = findItems(w->contentItem(), [](QQuickItem *i) {
            return i->objectName().startsWith(u"noteRow-"_s) && i->isVisible() && i->height() > 0;
        });
        std::sort(rows.begin(), rows.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene({0, 0}).y() < b->mapToScene({0, 0}).y(); });
        QStringList out;
        for (QQuickItem *r : rows)
            out << r->objectName().mid(8);
        return out;
    }
    static QStringList visibleIds(QQuickWindow *w)
    {
        QObject *e = objNamed(w, u"notesEngine"_s);
        QStringList out;
        if (!e)
            return out;
        for (const QVariant &v : e->property("visibleNotes").toList())
            out << v.toMap().value(u"id"_s).toString();
        return out;
    }
    static QString fieldText(QQuickWindow *w, const QString &name)
    {
        QQuickItem *f = shown(w, name);
        return f ? f->property("text").toString() : QStringLiteral("<missing>");
    }
    // Opens the new note form and fills it in.
    bool startNote(QQuickWindow *w, const QString &title, const QString &body)
    {
        QQuickItem *b = steady(w, u"newNoteButton"_s);
        if (!b)
            return false;
        clickItem(w, b);
        QQuickItem *t = steady(w, u"noteTitleField"_s);
        QQuickItem *y = steady(w, u"noteBodyField"_s);
        if (!t || !y)
            return false;
        t->setProperty("text", title);
        y->setProperty("text", body);
        return true;
    }
    QQuickWindow *openReady(int width = 1280, int height = 820)
    {
        QQuickWindow *w = openTab(width, height);
        if (!w)
            return nullptr;
        QObject *eng = objNamed(w, u"notesEngine"_s);
        if (!eng || !waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000))
            return nullptr;
        return w;
    }
    void failNext(const QString &method, int status, const QString &error)
    {
        Q_UNUSED(method);
        control({{u"notes"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, status}, {u"error"_s, error}, {u"path"_s, u"/notes"_s}}}}}});
    }

    // 2: a save the controller refuses keeps the form open with every letter, and says so in the form in plain words.
    void a_failed_save_keeps_the_text()
    {
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNote(w, u"Keep me"_s, u"Every letter stays"_s));
        failNext(u"POST"_s, 500, u"sqlite3.OperationalError: disk I/O error on notes"_s);
        QQuickItem *save = steady(w, u"saveNoteButton"_s);
        QVERIFY(save);
        clickItem(w, save);
        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/notes"_s) >= 1; }, 8000));
        QTest::qWait(600);
        QVERIFY2(shown(w, u"noteTitleField"_s), "the form closed although the save failed");
        QCOMPARE(fieldText(w, u"noteTitleField"_s), u"Keep me"_s);
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"Every letter stays"_s);
        QQuickItem *err = shown(w, u"noteFormError"_s);
        QVERIFY2(err, "no error inside the form");
        const QString words = err->property("text").toString();
        QVERIFY2(!words.contains(u"sqlite"_s, Qt::CaseInsensitive) && !words.contains(u"disk I/O"_s), qPrintable(words));
        QVERIFY(words.contains(u"not saved"_s));

        // the retry works: the form closes only once the note is saved, and the list shows it
        save = steady(w, u"saveNoteButton"_s);
        QVERIFY(save);
        clickItem(w, save);
        QVERIFY(waitFor([&] { return shown(w, u"noteTitleField"_s) == nullptr; }, 8000));
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 1; }, 8000));
    }

    // 2: the form stays open and says it is busy while the save is on its way; a second press sends nothing more.
    void a_save_on_its_way_keeps_the_form_open_and_sends_once()
    {
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNote(w, u"Slow one"_s, u"held"_s));
        control({{u"notes"_s, QJsonObject{{u"hold_create_ms"_s, 1500}}}});
        QQuickItem *save = steady(w, u"saveNoteButton"_s);
        QVERIFY(save);
        clickItem(w, save);
        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/notes"_s) >= 1; }, 4000));
        QVERIFY2(shown(w, u"noteTitleField"_s), "the form closed before the answer came");
        save = shown(w, u"saveNoteButton"_s);
        QVERIFY(save);
        QVERIFY2(!save->isEnabled(), "Save can be pressed again while saving");
        QVERIFY(save->property("text").toString().contains(u"Saving"_s));
        QTest::mouseClick(w, Qt::LeftButton, {}, centre(save));
        QMetaObject::invokeMethod(qobject_cast<QQuickItem *>(objNamed(w, u"notesTab"_s)), "saveForm");
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 1; }, 8000));
        QTest::qWait(300);
        QCOMPARE(countMethod(u"POST"_s, u"/notes"_s), 1);
        QVERIFY(shown(w, u"noteTitleField"_s) == nullptr);
        control({{u"notes"_s, QJsonObject{{u"hold_create_ms"_s, 0}}}});
    }

    // 2: a refused edit keeps the edited text in the form.
    void a_failed_edit_keeps_the_text()
    {
        addNotes({QJsonObject{{u"title"_s, u"Draft plan"_s}, {u"body"_s, u"first version"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY(row);
        clickItem(w, row);
        QQuickItem *edit = steady(w, u"editNoteButton"_s);
        QVERIFY2(edit, "no Edit button on the note");
        clickItem(w, edit);
        QQuickItem *body = steady(w, u"noteBodyField"_s);
        QVERIFY(body);
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"first version"_s);
        body->setProperty("text", u"second version, edited"_s);
        failNext(u"PATCH"_s, 500, u"internal: notes_store traceback"_s);
        clickItem(w, steady(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/notes/"_s) >= 1; }, 8000));
        QTest::qWait(600);
        QVERIFY2(shown(w, u"noteBodyField"_s), "the form closed although the edit failed");
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"second version, edited"_s);
        QQuickItem *err = shown(w, u"noteFormError"_s);
        QVERIFY2(err, "no error inside the form");
        QVERIFY(!err->property("text").toString().contains(u"traceback"_s));

        clickItem(w, steady(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyField"_s) == nullptr; }, 8000));
        QQuickItem *view = shown(w, u"noteBodyView"_s);
        QVERIFY(view);
        QVERIFY(waitFor([&] { return view->property("text").toString().contains(u"second version"_s); }, 4000));
        QCOMPARE(reqsOf(u"PATCH"_s, u"/notes/"_s).last().toObject().value(u"body"_s).toObject().value(u"body"_s).toString(),
                 u"second version, edited"_s);
    }

    // 3: the list follows create and delete: it is bound to a property that says when it changed.
    void the_list_updates_after_create_and_delete()
    {
        addNotes({QJsonObject{{u"title"_s, u"Existing"_s}, {u"body"_s, u"here"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 1; }, 8000));
        QVERIFY(startNote(w, u"Brand new"_s, u"fresh"_s));
        clickItem(w, steady(w, u"saveNoteButton"_s));
        QVERIFY2(waitFor([&] { return shownRowTitles(w).contains(u"note-0002"_s) && shownRowTitles(w).size() == 2; }, 8000),
                 qPrintable(shownRowTitles(w).join(u","_s)));
        QCOMPARE(shownRowTitles(w).first(), u"note-0002"_s);

        // the filter still applies to the list
        QObject *eng = objNamed(w, u"notesEngine"_s);
        eng->setProperty("searchText", u"brand"_s);
        QVERIFY(waitFor([&] { return shownRowTitles(w) == QStringList{u"note-0002"_s}; }, 4000));
        eng->setProperty("searchText", u""_s);
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 2; }, 4000));

        QQuickItem *row = steady(w, u"noteRow-note-0002"_s);
        QVERIFY(row);
        clickItem(w, row);
        QVERIFY(steady(w, u"deleteNoteButton"_s));
        clickItem(w, steady(w, u"deleteNoteButton"_s));
        QVERIFY(steady(w, u"confirmDeleteNoteButton"_s));
        clickItem(w, steady(w, u"confirmDeleteNoteButton"_s));
        QVERIFY2(waitFor([&] { return shownRowTitles(w) == QStringList{u"note-0001"_s}; }, 8000),
                 qPrintable(shownRowTitles(w).join(u","_s)));
    }

    // 4: a note created while the first load is still on its way does not leave the page loading.
    void create_during_load_does_not_hang()
    {
        addNotes({QJsonObject{{u"title"_s, u"Already there"_s}, {u"body"_s, u"old"_s}}});
        control({{u"notes"_s, QJsonObject{{u"hold_list_ms"_s, 2500}}}});
        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY(eng);
        QCOMPARE(eng->property("state").toString(), u"loading"_s);
        QVERIFY(startNote(w, u"Quick note"_s, u"made while loading"_s));
        clickItem(w, steady(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return noteIds(w).contains(u"note-0002"_s); }, 8000));
        QVERIFY2(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 6000),
                 qPrintable(u"state is "_s + eng->property("state").toString()));
        QTest::qWait(6000);   // the held loads land now: it is older than the new note and is dropped
        QCOMPARE(eng->property("state").toString(), u"ready"_s);
        QVERIFY2(shownRowTitles(w).contains(u"note-0002"_s), "the new note is not in the list");
        QVERIFY(shownRowTitles(w).contains(u"note-0001"_s));
        control({{u"notes"_s, QJsonObject{{u"hold_list_ms"_s, 0}}}});
    }

    // 5: another project chosen while the tab is open loads that project's notes.
    void a_new_project_loads()
    {
        addNotes({QJsonObject{{u"title"_s, u"taOS note"_s}, {u"body"_s, u"a"_s}},
                  QJsonObject{{u"project_id"_s, u"prj-site"_s}, {u"title"_s, u"Website note"_s}, {u"body"_s, u"b"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(waitFor([&] { return withText(w, u"taOS note"_s) != nullptr; }, 8000));
        selectProject(w, u"prj-site"_s);
        pick(w, u"notes"_s);   // a new project opens on its board
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY(waitFor([&] { return eng->property("projectId").toString() == u"prj-site"_s; }, 8000));
        QVERIFY2(waitFor([&] { return noteIds(w) == QStringList{u"note-0002"_s}; }, 8000), qPrintable(noteIds(w).join(u","_s)));
        QVERIFY(waitFor([&] { return withText(w, u"Website note"_s) != nullptr; }, 4000));
        QVERIFY(!withText(w, u"taOS note"_s));
        QVERIFY(countMethod(u"GET"_s, u"/api/projects/prj-site/notes"_s) >= 1);
    }

    // 5: an answer for the project the person left is dropped, and a draft of the old project is not kept.
    void an_answer_for_the_old_project_is_dropped()
    {
        addNotes({QJsonObject{{u"title"_s, u"taOS note"_s}, {u"body"_s, u"a"_s}},
                  QJsonObject{{u"project_id"_s, u"prj-site"_s}, {u"title"_s, u"Website note"_s}, {u"body"_s, u"b"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNote(w, u"Unsaved"_s, u"draft"_s));
        control({{u"notes"_s, QJsonObject{{u"hold_list_ms"_s, 1500}}}});
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QMetaObject::invokeMethod(eng, "refresh");
        QTest::qWait(100);
        selectProject(w, u"prj-site"_s);
        pick(w, u"notes"_s);
        QVERIFY(waitFor([&] { return eng->property("projectId").toString() == u"prj-site"_s; }, 8000));
        QVERIFY2(!shown(w, u"noteTitleField"_s), "the old project's form is still open");
        QTest::qWait(2500);
        control({{u"notes"_s, QJsonObject{{u"hold_list_ms"_s, 0}}}});
        QVERIFY2(waitFor([&] { return noteIds(w) == QStringList{u"note-0002"_s}; }, 8000), qPrintable(noteIds(w).join(u","_s)));
        QVERIFY(!withText(w, u"taOS note"_s));
    }

    // Coming back to the tab asks again, and an unsaved draft is still there.
    void coming_back_shows_fresh_notes_and_keeps_the_draft()
    {
        addNotes({QJsonObject{{u"title"_s, u"First"_s}, {u"body"_s, u"one"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 1; }, 8000));
        QVERIFY(startNote(w, u"Half written"_s, u"not saved yet"_s));
        const int gets = countMethod(u"GET"_s, u"/api/projects/prj-taos/notes"_s);
        pick(w, u"files"_s);
        QTest::qWait(300);
        addNotes({QJsonObject{{u"title"_s, u"Added elsewhere"_s}, {u"body"_s, u"two"_s}}});
        QCOMPARE(countMethod(u"GET"_s, u"/api/projects/prj-taos/notes"_s), gets);
        pick(w, u"notes"_s);
        QVERIFY2(waitFor([&] { return shownRowTitles(w).size() == 2; }, 8000), qPrintable(shownRowTitles(w).join(u","_s)));
        QCOMPARE(countMethod(u"GET"_s, u"/api/projects/prj-taos/notes"_s), gets + 1);
        QVERIFY2(shown(w, u"noteTitleField"_s), "the draft form closed while the tab was away");
        QCOMPARE(fieldText(w, u"noteTitleField"_s), u"Half written"_s);
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"not saved yet"_s);
    }

    // 6: only http and https links open; any other address stays text.
    void only_web_links_open()
    {
        addNotes({QJsonObject{{u"title"_s, u"Links"_s},
                              {u"body"_s, u"[a](javascript:alert%281%29) [b](file:///etc/hostname) [c](mailto:x@example.test) "
                                          "[d](HTTPS://example.test/ok) [e](https://example.test/two)"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY(row);
        clickItem(w, row);
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyView"_s) != nullptr; }, 8000));
        QObject *eng = objNamed(w, u"notesEngine"_s);
        for (const QString &bad : {u"javascript:alert(1)"_s, u"file:///etc/hostname"_s, u"mailto:x@example.test"_s,
                                   u"data:text/html,hi"_s, u"/relative/path"_s, u""_s}) {
            bool opened = true;
            QVERIFY(QMetaObject::invokeMethod(eng, "openLink", Q_RETURN_ARG(bool, opened), Q_ARG(QString, bad)));
            QVERIFY2(!opened, qPrintable(u"opened "_s + bad));
        }
        const QString html = shown(w, u"noteBodyView"_s)->property("text").toString();
        QVERIFY2(!html.contains(u"href=\"javascript"_s, Qt::CaseInsensitive), qPrintable(html));
        QVERIFY2(!html.contains(u"href=\"file:"_s, Qt::CaseInsensitive), qPrintable(html));
        QVERIFY2(!html.contains(u"href=\"mailto:"_s, Qt::CaseInsensitive), qPrintable(html));
        QVERIFY2(html.contains(u"href=\"HTTPS://example.test/ok\""_s), qPrintable(html));
        QVERIFY2(html.contains(u"href=\"https://example.test/two\""_s), qPrintable(html));
        QVERIFY2(html.contains(u"mailto:x@example.test"_s), qPrintable(html));
    }

    // 8: on the phone a delete that fails stays on the note and says so; one that works goes back to the list.
    void a_failed_delete_stays()
    {
        addNotes({QJsonObject{{u"title"_s, u"Phone note"_s}, {u"body"_s, u"on a phone"_s}}});
        QQuickWindow *w = openReady(390, 844);
        QVERIFY2(w, "notes tab did not open");
        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY(row);
        clickItem(w, row);
        QVERIFY(steady(w, u"deleteNoteButton"_s));
        clickItem(w, steady(w, u"deleteNoteButton"_s));
        QVERIFY(steady(w, u"confirmDeleteNoteButton"_s));
        failNext(u"DELETE"_s, 500, u"IntegrityError: FOREIGN KEY constraint failed"_s);
        control({{u"notes"_s, QJsonObject{{u"hold_delete_ms"_s, 800}}}});
        clickItem(w, steady(w, u"confirmDeleteNoteButton"_s));
        QTest::qWait(300);
        QVERIFY2(shown(w, u"noteBodyView"_s), "the phone left the note before the answer came");
        QVERIFY(waitFor([&] { return countMethod(u"DELETE"_s, u"/notes/"_s) >= 1; }, 8000));
        QTest::qWait(500);
        QVERIFY2(shown(w, u"noteBodyView"_s), "the phone went back although the delete failed");
        QVERIFY2(shown(w, u"confirmDeleteNoteButton"_s), "the confirmation closed although the delete failed");
        QQuickItem *err = shown(w, u"noteDeleteError"_s);
        QVERIFY2(err, "no error shown after the failed delete");
        QVERIFY(!err->property("text").toString().contains(u"IntegrityError"_s));
        QVERIFY(err->property("text").toString().contains(u"not deleted"_s));
        QCOMPARE(noteIds(w).size(), 1);

        control({{u"notes"_s, QJsonObject{{u"hold_delete_ms"_s, 0}}}});
        clickItem(w, steady(w, u"confirmDeleteNoteButton"_s));
        QVERIFY(waitFor([&] { return noteIds(w).isEmpty(); }, 8000));
        QVERIFY2(waitFor([&] { return shown(w, u"noteBodyView"_s) == nullptr && shown(w, u"newNoteButton"_s) != nullptr; }, 4000),
                 "the phone did not go back to the list after the delete");
    }

    // 7: the author is a name, never a raw id; an author nobody knows reads "Unknown".
    void the_author_is_a_name()
    {
        addNotes({QJsonObject{{u"title"_s, u"By the owner"_s}, {u"body"_s, u"x"_s}, {u"author_id"_s, u"usr_1"_s}},
                  QJsonObject{{u"title"_s, u"By an agent"_s}, {u"body"_s, u"y"_s}, {u"author_id"_s, u"ag-7f3a21"_s}, {u"author_kind"_s, u"agent"_s}},
                  QJsonObject{{u"title"_s, u"By a stranger"_s}, {u"body"_s, u"z"_s}, {u"author_id"_s, u"usr_gone_77"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 3; }, 8000));
        QVERIFY2(waitFor([&] { return withText(w, u"taOS dev"_s) != nullptr; }, 8000), "the agent's name is not shown");
        QVERIFY2(withText(w, u"Alex"_s), "the owner's name is not shown");
        QVERIFY2(withText(w, u"Unknown"_s), "an unknown author does not read Unknown");
        for (const QString &id : {u"usr_1"_s, u"ag-7f3a21"_s, u"usr_gone_77"_s})
            QVERIFY2(!withText(w, id), qPrintable(u"raw id shown: "_s + id));
        QQuickItem *row = steady(w, u"noteRow-note-0002"_s);
        clickItem(w, row);
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyView"_s) != nullptr; }, 8000));
        QVERIFY(withText(w, u"taOS dev"_s));
    }

    // 9 and ALSO: one object tree, each name once, and the app starts with no "Unable to assign [undefined]"
    // and no "no glyph named".
    void the_page_is_one_tree_and_starts_clean()
    {
        addNotes({QJsonObject{{u"title"_s, u"One"_s}, {u"body"_s, u"[x](https://example.test)"_s}}});
        g_notesWarnings.clear();
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY(row);
        clickItem(w, row);
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyView"_s) != nullptr; }, 8000));
        for (const QString &n : {u"newNoteButton"_s, u"notesFilterField"_s, u"noteList"_s, u"noteBodyView"_s,
                                 u"deleteNoteButton"_s, u"editNoteButton"_s})
            QVERIFY2(allNamed(w, n).size() == 1, qPrintable(u"%1 exists %2 times"_s.arg(n).arg(allNamed(w, n).size())));
        QQuickItem *newBtn = shown(w, u"newNoteButton"_s);
        QVERIFY2(newBtn && newBtn->height() >= 30 && newBtn->width() >= 60,
                 qPrintable(u"desktop: New note is %1 x %2"_s.arg(newBtn ? newBtn->width() : -1).arg(newBtn ? newBtn->height() : -1)));
        QVERIFY(startNote(w, u"T"_s, u"B"_s));
        for (const QString &n : {u"noteTitleField"_s, u"noteBodyField"_s, u"saveNoteButton"_s, u"cancelNoteButton"_s})
            QVERIFY2(allNamed(w, n).size() == 1, qPrintable(u"%1 exists %2 times"_s.arg(n).arg(allNamed(w, n).size())));

        // the phone shape uses the same tree
        w->resize(390, 844);
        QTest::qWait(800);
        for (const QString &n : {u"newNoteButton"_s, u"notesFilterField"_s, u"noteList"_s, u"noteTitleField"_s,
                                 u"noteBodyField"_s, u"saveNoteButton"_s, u"cancelNoteButton"_s})
            QVERIFY2(allNamed(w, n).size() == 1, qPrintable(u"phone: %1 exists %2 times"_s.arg(n).arg(allNamed(w, n).size())));
        for (const QString &n : {u"saveNoteButton"_s, u"cancelNoteButton"_s, u"noteBackButton"_s, u"noteTitleField"_s}) {
            QQuickItem *b = shown(w, n);
            QVERIFY2(b, qPrintable(u"phone: "_s + n + u" not shown"));
            QVERIFY2(b->height() >= 44, qPrintable(u"phone: %1 is %2 px high"_s.arg(n).arg(b->height())));
        }
        QVERIFY2(g_notesWarnings.isEmpty(), qPrintable(g_notesWarnings.join(u"\n"_s)));
    }

    // A project member that neither the agent registry nor the signed-in person names has no name anywhere:
    // the author reads "Unknown", and the raw id is nowhere a person reads, accessible names included.
    void a_member_without_a_name_reads_unknown()
    {
        addNotes({QJsonObject{{u"title"_s, u"Gone agent note"_s}, {u"body"_s, u"left behind"_s}, {u"author_id"_s, u"ag-gone99"_s}, {u"author_kind"_s, u"agent"_s}},
                  QJsonObject{{u"title"_s, u"Human member note"_s}, {u"body"_s, u"hello"_s}, {u"author_id"_s, u"ct-maya"_s}, {u"author_kind"_s, u"user"_s}},
                  QJsonObject{{u"title"_s, u"Known agent note"_s}, {u"body"_s, u"hi"_s}, {u"author_id"_s, u"ag-7f3a21"_s}, {u"author_kind"_s, u"agent"_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(waitFor([&] { return shownRowTitles(w).size() == 3; }, 8000));
        QVERIFY(waitFor([&] { return withText(w, u"taOS dev"_s) != nullptr; }, 8000));
        QTest::qWait(1500);
        const QStringList raw{u"ag-gone99"_s, u"ct-maya"_s};
        for (const QString &id : raw)
            QVERIFY2(!withText(w, id), qPrintable(u"raw id shown in the list: "_s + id));
        int unknown = 0;
        for (QQuickItem *i : findItems(w->contentItem(), [](QQuickItem *x) { return x->isVisible(); }))
            if (i->property("text").toString().startsWith(u"Unknown"_s))
                ++unknown;
        QVERIFY2(unknown >= 2, qPrintable(u"authors without a name reading Unknown: %1"_s.arg(unknown)));
        for (const QString &n : {u"noteRow-note-0001"_s, u"noteRow-note-0002"_s}) {
            QQuickItem *row = steady(w, n);
            QVERIFY(row);
            clickItem(w, row);
            QVERIFY(waitFor([&] { return shown(w, u"noteBodyView"_s) != nullptr; }, 8000));
            QTest::qWait(500);
            QVERIFY2(withText(w, u"Unknown"_s), "the open note does not say Unknown");
            for (const QString &id : raw) {
                QVERIFY2(!withText(w, id), qPrintable(u"raw id shown in the note: "_s + id));
                QVERIFY2(!accessibleHas(w, id), qPrintable(u"raw id in an accessible name: "_s + id));
            }
        }
        // asking again for a name nobody has does not go on and on
        const int before = registryReqs();
        QTest::qWait(2500);
        QVERIFY2(registryReqs() - before <= 1, qPrintable(u"registry asked %1 more times"_s.arg(registryReqs() - before)));
    }

    // Links in the note take the accent colour, not Qt's own dark blue.
    void links_take_the_accent_colour()
    {
        addNotes({QJsonObject{{u"title"_s, u"Links"_s}, {u"body"_s, u"See [the site](https://taos.my) and [mail](mailto:x@example.test)."_s}}});
        QQuickWindow *w = openReady();
        QVERIFY2(w, "notes tab did not open");
        QQuickItem *row = steady(w, u"noteRow-note-0001"_s);
        QVERIFY(row);
        clickItem(w, row);
        QQuickItem *view = nullptr;
        QVERIFY(waitFor([&] { view = shown(w, u"noteBodyView"_s); return view != nullptr; }, 8000));
        QObject *look = qmlEngine(w)->singletonInstance<QObject *>(u"Taos.Apps"_s, u"Look"_s);
        QVERIFY(look);
        const QColor accent = look->property("accent").value<QColor>();
        auto *qtd = view->property("textDocument").value<QQuickTextDocument *>();
        QVERIFY(qtd && qtd->textDocument());
        QTextDocument *doc = qtd->textDocument();
        int links = 0;
        for (QTextBlock b = doc->begin(); b != doc->end(); b = b.next()) {
            for (auto it = b.begin(); !it.atEnd(); ++it) {
                const QTextFragment f = it.fragment();
                if (!f.isValid() || !f.charFormat().isAnchor())
                    continue;
                ++links;
                const QColor c = f.charFormat().foreground().color();
                QVERIFY2(c == accent, qPrintable(u"link %1 is %2, accent is %3"_s.arg(f.text(), c.name(), accent.name())));
            }
        }
        QVERIFY2(links == 1, qPrintable(u"links in the note: %1"_s.arg(links)));
    }

};

QTEST_MAIN(TstProjectsNotes)
#include "tst_projects_notes.moc"


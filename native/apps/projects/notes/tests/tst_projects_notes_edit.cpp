// SPDX-License-Identifier: AGPL-3.0-or-later
// Text a person wrote is never lost: a failed save, a change made elsewhere, leaving, changing project, closing, signing out.
#include <QColor>
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QQmlEngine>
#include <QQmlPropertyMap>
#include <QQuickWindow>
#include <QTemporaryDir>

#include "apphost.h"
#include "notedraft.h"
#include "notesengine.h"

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
QObject *objNamed(QQuickWindow *w, const QString &name)
{
    QQuickItem *t = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"notesTab"_s; });
    if (!t)
        return nullptr;
    return t->objectName() == name ? t : t->findChild<QObject *>(name, Qt::FindChildrenRecursively);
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
} // namespace

class TstProjectsNotesEdit : public QObject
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
    static bool pick(QQuickWindow *w, const QString &id)
    {
        QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
        return reg && QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, id));
    }
    static void selectProject(QQuickWindow *w, const QString &id)
    {
        QMetaObject::invokeMethod(w->findChild<QObject *>(u"engine"_s), "selectProject", Q_ARG(QString, id));
    }
    void addNotes(const QJsonArray &notes) { control({{u"notes"_s, QJsonObject{{u"add"_s, notes}}}}); }
    void failNext(const QString &method)
    {
        control({{u"notes"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"disk I/O error"_s},
                                                                       {u"path"_s, u"/notes"_s}, {u"method"_s, method}}}}}});
    }
    void hold(const QString &what, int ms) { control({{u"notes"_s, QJsonObject{{what, ms}}}}); }
    void changeElsewhere(const QString &title, const QString &body, double at)
    {
        control({{u"notes"_s, QJsonObject{{u"replace"_s, QJsonObject{{u"id"_s, u"note-0001"_s}, {u"title"_s, title},
                                                                     {u"body"_s, body}, {u"updated_at"_s, at}}}}}});
    }
    /// What the last request of this kind sent as its body text, and where.
    QJsonObject lastReq(const QString &method)
    {
        QJsonObject last;
        for (const QJsonValue &v : noteReqs())
            if (v.toObject().value(u"method"_s).toString() == method)
                last = v.toObject();
        return last;
    }
    QString lastBody(const QString &method) { return lastReq(method).value(u"body"_s).toObject().value(u"body"_s).toString(); }
    static QString asking(QQuickWindow *w)
    {
        QObject *e = objNamed(w, u"notesEngine"_s);
        return e ? e->property("asking").toString() : u"<no engine>"_s;
    }
    static bool asks(QQuickWindow *w, const QString &kind)
    {
        return waitFor([&] { return asking(w) == kind && steady(w, u"noteLeaveSave"_s); }, 6000);
    }
    static bool press(QQuickWindow *w, const QString &name)
    {
        QQuickItem *b = steady(w, name);
        if (b)
            clickItem(w, b);
        return b != nullptr;
    }
    static bool dialogGone(QQuickWindow *w) { return waitFor([&] { return asking(w).isEmpty() && !shown(w, u"noteLeaveBox"_s); }, 6000); }
    static bool toProject(QQuickWindow *w, const QString &id)
    {
        selectProject(w, id);
        pick(w, u"notes"_s);
        return waitFor([&] { return objNamed(w, u"notesEngine"_s)->property("projectId").toString() == id; }, 6000);
    }
    /// The note opened for editing, with new text in it that is not saved.
    QQuickWindow *editing(const QString &text)
    {
        addNotes({QJsonObject{{u"title"_s, u"Note A"_s}, {u"body"_s, u"aaa"_s}, {u"updated_at"_s, 1000.0}},
                  QJsonObject{{u"title"_s, u"Note B"_s}, {u"body"_s, u"bbb"_s}, {u"updated_at"_s, 900.0}}});
        QQuickWindow *w = openTab();
        if (!w || !openForEdit(w, u"noteRow-note-0001"_s))
            return nullptr;
        shown(w, u"noteBodyField"_s)->setProperty("text", text);
        return shown(w, u"noteUnsavedMark"_s) ? w : nullptr;
    }
    QString fieldText(QQuickWindow *w, const QString &name)
    {
        QQuickItem *f = shown(w, name);
        return f ? f->property("text").toString() : QStringLiteral("<missing>");
    }
    QQuickWindow *openTab(int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        if (!waitFor([&] { QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s); return reg && reg->property("ids").toStringList().contains(u"notes"_s); }, 8000))
            return nullptr;
        pick(w, u"notes"_s);
        if (!waitFor([&] { auto *p = qobject_cast<QQuickItem *>(objNamed(w, u"notesTab"_s)); return p && p->isVisible() && objNamed(w, u"notesEngine"_s); }, 8000))
            return nullptr;
        QObject *eng = objNamed(w, u"notesEngine"_s);
        if (!eng || !waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000))
            return nullptr;
        return w;
    }
    bool startNew(QQuickWindow *w, const QString &title, const QString &body)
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
    bool openForEdit(QQuickWindow *w, const QString &rowName)
    {
        QQuickItem *row = steady(w, rowName);
        if (!row)
            return false;
        clickItem(w, row);
        QQuickItem *edit = steady(w, u"editNoteButton"_s);
        if (!edit)
            return false;
        clickItem(w, edit);
        return steady(w, u"noteBodyField"_s) != nullptr;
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

    void a_failed_save_keeps_the_draft()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNew(w, u"Draft title"_s, u"Draft body that must stay"_s));
        failNext(u"POST"_s);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteFormError"_s) != nullptr; }));
        QCOMPARE(fieldText(w, u"noteTitleField"_s), u"Draft title"_s);
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"Draft body that must stay"_s);
        QVERIFY(shown(w, u"noteFormError"_s)->property("text").toString().contains(u"not saved"_s));
        QCOMPARE(fieldText(w, u"saveNoteButton"_s), u"Try again"_s);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return noteIds(w).size() == 1 && !shown(w, u"noteTitleField"_s); }));
    }

    // Both full texts are on the page, and nothing is sent until one is chosen. My text over a version nobody saw is
    // a new conflict.
    void changed_elsewhere_shows_both()
    {
        QQuickWindow *w = editing(u"my local version"_s);
        QVERIFY(w);
        changeElsewhere(u"Their title"_s, u"their first line\ntheir last line"_s, 2000);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteConflictBox"_s) != nullptr; }));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"my local version"_s);
        QCOMPARE(fieldText(w, u"noteConflictTheirTitle"_s), u"Their title"_s);
        QCOMPARE(fieldText(w, u"noteConflictTheirs"_s), u"their first line\ntheir last line"_s);
        QVERIFY2(!shown(w, u"saveNoteButton"_s), "Save would write over their text without a choice");
        QTest::keySequence(w, QKeySequence::Save);
        QTest::qWait(300);
        QCOMPARE(countMethod(u"PATCH"_s, u"/notes/"_s), 0);

        changeElsewhere(u"Third title"_s, u"a third version"_s, 3000);
        QVERIFY(press(w, u"noteConflictKeepMine"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteConflictTheirs"_s) == u"a third version"_s; }));
        QCOMPARE(countMethod(u"PATCH"_s, u"/notes/"_s), 0);
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"my local version"_s);

        QVERIFY(press(w, u"noteConflictKeepMine"_s));
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s); }));
        QCOMPARE(lastBody(u"PATCH"_s), u"my local version"_s);
    }

    void use_theirs_takes_the_other_version()
    {
        QQuickWindow *w = editing(u"my local version"_s);
        QVERIFY(w);
        changeElsewhere(u"Their title"_s, u"their version"_s, 2000);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(press(w, u"noteConflictUseTheirs"_s));
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s) && fieldText(w, u"noteBodyView"_s).contains(u"their version"_s); }));
        QCOMPARE(countMethod(u"PATCH"_s, u"/notes/"_s), 0);
        // the form starts from their version now, and saves without a conflict
        QVERIFY(press(w, u"editNoteButton"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteBodyField"_s) == u"their version"_s; }));
        shown(w, u"noteBodyField"_s)->setProperty("text", u"mine on top"_s);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return lastBody(u"PATCH"_s) == u"mine on top"_s; }));
    }

    void deleted_elsewhere_becomes_a_new_note()
    {
        QQuickWindow *w = editing(u"text of a deleted note"_s);
        QVERIFY(w);
        control({{u"notes"_s, QJsonObject{{u"remove"_s, u"note-0001"_s}}}});
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteFormError"_s) != nullptr; }));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"text of a deleted note"_s);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return lastBody(u"POST"_s) == u"text of a deleted note"_s && !shown(w, u"noteBodyField"_s); }));
    }

    // Deleted between the read before the save and the write: the next press makes the new note.
    void deleted_while_the_save_is_on_its_way()
    {
        QQuickWindow *w = editing(u"text of a note that went"_s);
        QVERIFY(w);
        hold(u"hold_update_ms"_s, 800);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/notes/"_s) == 1; }));
        control({{u"notes"_s, QJsonObject{{u"remove"_s, u"note-0001"_s}}}});
        hold(u"hold_update_ms"_s, 0);
        QVERIFY(waitFor([&] { return shown(w, u"noteFormError"_s) != nullptr; }));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"text of a note that went"_s);
        QVERIFY(shown(w, u"noteFormError"_s)->property("text").toString().contains(u"deleted somewhere else"_s));
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY2(waitFor([&] { return lastBody(u"POST"_s) == u"text of a note that went"_s && !shown(w, u"noteBodyField"_s); }),
                 "one more press does not make the new note");
    }

    // A save still on its way when the person changes is nobody's on this screen any more.
    void a_late_answer_does_not_reach_the_next_person_data()
    {
        QTest::addColumn<QString>("held");
        QTest::addColumn<bool>("gone");
        QTest::newRow("the write") << u"hold_update_ms"_s << false;
        QTest::newRow("the read before it") << u"hold_list_ms"_s << false;
        QTest::newRow("the read, note gone") << u"hold_list_ms"_s << true;
    }
    void a_late_answer_does_not_reach_the_next_person()
    {
        QFETCH(QString, held);
        QFETCH(bool, gone);
        QQuickWindow *w = editing(u"written by alex"_s);
        QVERIFY(w);
        QObject *e = objNamed(w, u"notesEngine"_s);
        const bool write = held == u"hold_update_ms"_s;
        const QString method = write ? u"PATCH"_s : u"GET"_s;
        const int before = countMethod(method, u"/prj-taos/notes"_s);
        if (gone)
            control({{u"notes"_s, QJsonObject{{u"remove"_s, u"note-0001"_s}}}});
        hold(held, 1500);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return countMethod(method, u"/prj-taos/notes"_s) == before + 1; }));
        hold(held, 0);
        e->setProperty("personId", u"sam-id"_s);
        QVERIFY2(!e->property("busy").toBool(), "the next person is kept waiting for a save that is not theirs");
        if (!gone) {
            QMetaObject::invokeMethod(e, "startNew");
            e->setProperty("draftBody", u"written by sam"_s);
        }
        QTest::qWait(2200);
        QCOMPARE(e->property("draftOpen").toBool(), !gone);
        QCOMPARE(e->property("draftBody").toString(), gone ? QString() : u"written by sam"_s);
        QVERIFY2(!e->property("hasConflict").toBool(), "the next person is shown a conflict");
        QCOMPARE(e->property("actionError").toString(), QString());
    }

    // The next person's own waiting text is back while the other one's save is still on its way.
    void a_late_save_does_not_drop_the_next_persons_waiting_text()
    {
        addNotes({QJsonObject{{u"title"_s, u"Note A"_s}, {u"body"_s, u"aaa"_s}, {u"updated_at"_s, 1000.0}}});
        QQuickWindow *w = openTab();
        QVERIFY(w);
        QObject *e = objNamed(w, u"notesEngine"_s);
        QVERIFY(waitFor([&] { return !e->property("personId").toString().isEmpty(); }));
        const QString alex = e->property("personId").toString();
        e->setProperty("personId", u"sam-id"_s);
        QMetaObject::invokeMethod(e, "startNew");
        e->setProperty("draftBody", u"sam was here first"_s);
        e->setProperty("personId", alex);
        QVERIFY(!e->property("draftOpen").toBool());
        QVERIFY(openForEdit(w, u"noteRow-note-0001"_s));
        shown(w, u"noteBodyField"_s)->setProperty("text", u"written by alex"_s);
        hold(u"hold_update_ms"_s, 1500);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/notes/"_s) == 1; }));
        hold(u"hold_update_ms"_s, 0);
        e->setProperty("personId", u"sam-id"_s);
        QCOMPARE(e->property("draftBody").toString(), u"sam was here first"_s);
        QTest::qWait(2200);
        QCOMPARE(e->property("draftBody").toString(), u"sam was here first"_s);
    }

    // Ctrl+S is for the form, not for what is behind the question.
    void ctrl_s_does_nothing_behind_the_question()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNew(w, u"Kept"_s, u"kept in taos"_s));
        QVERIFY(toProject(w, u"prj-site"_s));
        QVERIFY(asks(w, u"project"_s));
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QVERIFY(startNew(w, u"Site"_s, u"written in site"_s));
        QVERIFY(toProject(w, u"prj-taos"_s));
        QVERIFY(asks(w, u"project"_s));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"kept in taos"_s);
        QTest::keySequence(w, QKeySequence::Save);
        QTest::qWait(500);
        QCOMPARE(countMethod(u"POST"_s, u"/notes"_s), 0);
        // the same key saves once nothing is asked, so it did reach the window above
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QTest::keySequence(w, QKeySequence::Save);
        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/api/projects/prj-taos/notes"_s) == 1; }));
    }

    // Back or Cancel: Stay changes nothing, Escape is Stay, Discard goes, Save saves and goes.
    void leaving_with_unsaved_text_asks()
    {
        QQuickWindow *w = editing(u"changed but not saved"_s);
        QVERIFY(w);
        QVERIFY(press(w, u"cancelNoteButton"_s));
        QVERIFY2(asks(w, u"leave"_s), "nothing asked");
        QVERIFY(fieldText(w, u"noteLeaveTitle"_s).contains(u"Note A"_s));
        QVERIFY2(shown(w, u"noteLeaveSave"_s)->hasActiveFocus(), "the keyboard is not in the question");
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"changed but not saved"_s);

        QVERIFY(press(w, u"cancelNoteButton"_s));
        QVERIFY(asks(w, u"leave"_s));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(dialogGone(w));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"changed but not saved"_s);

        QVERIFY(press(w, u"cancelNoteButton"_s));
        QVERIFY(asks(w, u"leave"_s));
        QVERIFY(press(w, u"noteLeaveDiscard"_s));
        QVERIFY(dialogGone(w));
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s) && fieldText(w, u"noteBodyView"_s).contains(u"aaa"_s); }));
        QCOMPARE(countMethod(u"PATCH"_s, u"/notes/"_s), 0);

        QVERIFY(press(w, u"editNoteButton"_s));
        QVERIFY(steady(w, u"noteBodyField"_s));
        shown(w, u"noteBodyField"_s)->setProperty("text", u"saved on the way out"_s);
        QVERIFY(press(w, u"cancelNoteButton"_s));
        QVERIFY(asks(w, u"leave"_s));
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s); }));
        QCOMPARE(lastBody(u"PATCH"_s), u"saved on the way out"_s);
    }

    void unchanged_text_does_not_ask()
    {
        addNotes({QJsonObject{{u"title"_s, u"Windows"_s}, {u"body"_s, u"one\r\ntwo\u00a0three\u2028four"_s}, {u"updated_at"_s, 1000.0}}});
        QQuickWindow *w = openTab();
        QVERIFY(w && openForEdit(w, u"noteRow-note-0001"_s));
        QVERIFY2(!shown(w, u"noteUnsavedMark"_s), "opening a note counts as a change");
        QTRY_VERIFY(shown(w, u"noteBodyField"_s)->hasActiveFocus());
        QTest::keyClick(w, 'x');
        QVERIFY(waitFor([&] { return shown(w, u"noteUnsavedMark"_s) != nullptr; }));
        QTest::keyClick(w, Qt::Key_Backspace);
        QVERIFY(waitFor([&] { return !shown(w, u"noteUnsavedMark"_s); }));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s); }));
        QCOMPARE(asking(w), QString());
    }

    void opening_another_note_with_a_draft_asks()
    {
        QQuickWindow *w = editing(u"unsaved edit"_s);
        QVERIFY(w);
        QVERIFY(press(w, u"noteRow-note-0002"_s));
        QVERIFY(asks(w, u"leave"_s));
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"unsaved edit"_s);
        QVERIFY(press(w, u"noteRow-note-0002"_s));
        QVERIFY(asks(w, u"leave"_s));
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteBodyView"_s).contains(u"bbb"_s); }));
        QCOMPARE(lastBody(u"PATCH"_s), u"unsaved edit"_s);
    }

    // "Save" that fails leaves you where you are, and a later save does not carry you off.
    void a_failed_save_and_leave_does_not_leave_later()
    {
        QQuickWindow *w = editing(u"unsaved edit"_s);
        QVERIFY(w);
        failNext(u"PATCH"_s);
        QVERIFY(press(w, u"noteRow-note-0002"_s));
        QVERIFY(asks(w, u"leave"_s));
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteFormError"_s) != nullptr; }));
        QVERIFY(dialogGone(w));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"unsaved edit"_s);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s); }));
        QTest::qWait(300);
        QCOMPARE(objNamed(w, u"notesEngine"_s)->property("currentNoteId").toString(), u"note-0001"_s);
    }

    void a_project_switch_asks()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNew(w, u"Unsaved"_s, u"draft in taos"_s));
        QVERIFY(toProject(w, u"prj-site"_s));
        QVERIFY2(asks(w, u"project"_s), "nothing asked");
        // kept: it is not shown in the other project, and is there again on the way back
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QVERIFY(!shown(w, u"noteTitleField"_s));
        QVERIFY(toProject(w, u"prj-taos"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteTitleField"_s) == u"Unsaved"_s; }));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"draft in taos"_s);
        QCOMPARE(asking(w), QString());
        // saved from the other project: it goes to its own
        QVERIFY(toProject(w, u"prj-site"_s));
        QVERIFY(asks(w, u"project"_s));
        failNext(u"POST"_s);
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY2(waitFor([&] { return shown(w, u"noteLeaveError"_s) != nullptr; }), "a failed save says nothing");
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY(dialogGone(w));
        QCOMPARE(lastBody(u"POST"_s), u"draft in taos"_s);
        QCOMPARE(countMethod(u"POST"_s, u"/api/projects/prj-site/notes"_s), 0);
        QVERIFY2(noteIds(w).isEmpty(), "the note shows in a project it is not in");
        // thrown away: gone on the way back
        QVERIFY(startNew(w, u"Away"_s, u"with it"_s));
        QVERIFY(toProject(w, u"prj-taos"_s));
        QVERIFY(asks(w, u"project"_s));
        QVERIFY(press(w, u"noteLeaveDiscard"_s));
        QVERIFY(dialogGone(w));
        QVERIFY(toProject(w, u"prj-site"_s));
        QTest::qWait(300);
        QVERIFY(!shown(w, u"noteTitleField"_s));
    }

    void a_save_on_its_way_goes_on_during_a_switch()
    {
        QQuickWindow *w = editing(u"on its way"_s);
        QVERIFY(w);
        hold(u"hold_update_ms"_s, 1200);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/notes/"_s) == 1; }));
        QVERIFY(toProject(w, u"prj-site"_s));
        QTest::qWait(200);
        QCOMPARE(asking(w), QString());
        QVERIFY(toProject(w, u"prj-taos"_s));
        QMetaObject::invokeMethod(objNamed(w, u"notesTab"_s), "saveForm");
        QVERIFY(waitFor([&] { return !shown(w, u"noteBodyField"_s); }));
        QTest::qWait(300);
        QCOMPARE(countMethod(u"PATCH"_s, u"/notes/"_s), 1);
        QCOMPARE(asking(w), QString());
        hold(u"hold_update_ms"_s, 0);
    }

    // From another project there is nothing to compare with: the text is kept, and its own project shows both.
    void changed_elsewhere_after_a_switch_keeps_the_text()
    {
        QQuickWindow *w = editing(u"mine"_s);
        QVERIFY(w);
        changeElsewhere(u"Their title"_s, u"theirs"_s, 2000);
        QVERIFY(toProject(w, u"prj-site"_s));
        QVERIFY(asks(w, u"project"_s));
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteLeaveError"_s) != nullptr; }));
        QVERIFY2(!shown(w, u"noteLeaveSave"_s), "Save is offered although it cannot work from here");
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QVERIFY(toProject(w, u"prj-taos"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteBodyField"_s) == u"mine"_s; }));
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteConflictTheirs"_s) == u"theirs"_s; }));
        QCOMPARE(countMethod(u"PATCH"_s, u"/notes/"_s), 0);
    }

    // The two answers are on the page in every shape, down to a small window.
    void the_conflict_fits_the_page()
    {
        QQuickWindow *w = editing(u"mine\n"_s.repeated(40));
        QVERIFY(w);
        changeElsewhere(u"A title as long as a title gets when nobody stops to think about it"_s, u"theirs\n"_s.repeated(40), 2000);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteConflictBox"_s) != nullptr; }));
        for (const QSize size : {QSize(1280, 820), QSize(800, 700), QSize(390, 844), QSize(390, 700), QSize(390, 560)}) {
            w->resize(size);
            QTest::qWait(400);
            QQuickItem *tab = shown(w, u"notesTab"_s), *box = shown(w, u"noteConflictBox"_s);
            QVERIFY(tab && box);
            const qreal over = box->mapToItem(tab, QPointF(0, box->height())).y() - tab->height();
            QVERIFY2(over <= 0, qPrintable(u"%1 x %2: the box ends %3 px below the page"_s.arg(size.width()).arg(size.height()).arg(over)));
        }
    }

    void closing_the_window_asks()
    {
        QQuickWindow *w = editing(u"not saved at closing"_s);
        QVERIFY(w);
        w->close();
        QVERIFY2(w->isVisible(), "the window closed with unsaved text");
        QVERIFY(asks(w, u"close"_s));
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QVERIFY(w->isVisible());
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"not saved at closing"_s);
        // also when the draft waits in another project
        QVERIFY(toProject(w, u"prj-site"_s));
        QVERIFY(asks(w, u"project"_s));
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        w->close();
        QVERIFY(asks(w, u"close"_s));
        QVERIFY(press(w, u"noteLeaveSave"_s));
        QVERIFY2(waitFor([&] { return !w->isVisible(); }), "the window stays after the text was saved");
        QCOMPARE(lastBody(u"PATCH"_s), u"not saved at closing"_s);
    }

    void signing_out_keeps_the_text_for_its_writer()
    {
        const QString secret = u"only-in-memory-4711"_s;
        QQuickWindow *w = editing(secret);
        QVERIFY(w);
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return !board->property("currentUserId").toString().isEmpty(); }));
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return !objNamed(w, u"notesEngine"_s); }));
        QTest::qWait(400);
        QVERIFY2(!shown(w, u"noteLeaveBox"_s) && !withText(w, secret), "the signed-out window still shows the note");
        const QString out = qEnvironmentVariable("TAOS_NOTES_SHOTS");
        if (!out.isEmpty())
            w->grabWindow().save(out + u"/signed-out.png"_s);
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files)) {
            QFile file(m_cache.path() + u'/' + f);
            QVERIFY(file.open(QIODevice::ReadOnly));
            QVERIFY2(!file.readAll().contains(secret.toUtf8()), qPrintable(f));
        }
        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QVERIFY(m_host->waitSignedIn());
        QVERIFY(waitFor([&] { return board->property("state").toString() == u"ready"_s; }, 15000));
        QVERIFY(waitFor([&] { return objNamed(w, u"notesEngine"_s) != nullptr || !pick(w, u"notes"_s); }));
        QVERIFY(toProject(w, u"prj-taos"_s));
        QVERIFY(waitFor([&] { return fieldText(w, u"noteBodyField"_s) == secret; }));
        QVERIFY(shown(w, u"noteUnsavedMark"_s));
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return lastBody(u"PATCH"_s) == secret; }));
    }

    void another_person_never_gets_the_text()
    {
        QObject window;
        auto *e = new Taos::ProjectsApp::NotesEngine;
        e->setKeeper(&window);
        e->setPersonId(u"alex-id"_s);
        e->setProjectId(u"prj-taos"_s);
        e->startNew();
        e->setDraftBody(u"alex wrote this"_s);
        e->setPersonId({});
        QVERIFY(!e->draftOpen());
        e->setPersonId(u"sam-id"_s);
        QVERIFY2(!e->draftOpen(), "Sam sees what Alex wrote");
        delete e;

        Taos::ProjectsApp::NotesEngine again;      // the page is made anew after a sign-in
        again.setProjectId(u"prj-taos"_s);
        again.setPersonId(u"alex-id"_s);
        again.setKeeper(&window);
        QCOMPARE(again.draftBody(), u"alex wrote this"_s);
        QVERIFY(again.draftDirty());
    }

    void leaving_during_a_conflict_offers_no_save()
    {
        QQuickWindow *w = editing(u"my local version"_s);
        QVERIFY(w);
        changeElsewhere(u"Their title"_s, u"their text"_s, 2000);
        QVERIFY(press(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteConflictBox"_s) != nullptr; }));
        w->close();
        QVERIFY(waitFor([&] { return asking(w) == u"close"_s && steady(w, u"noteLeaveStay"_s); }));
        QVERIFY2(!shown(w, u"noteLeaveSave"_s), "Save cannot work before one of the two texts is chosen");
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QMetaObject::invokeMethod(objNamed(w, u"notesEngine"_s), "leave");
        QVERIFY(waitFor([&] { return asking(w) == u"leave"_s && steady(w, u"noteLeaveStay"_s); }));
        QVERIFY(!shown(w, u"noteLeaveSave"_s));
        QVERIFY(press(w, u"noteLeaveStay"_s));
        QVERIFY(dialogGone(w));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"my local version"_s);
        QVERIFY(shown(w, u"noteConflictBox"_s));
    }

    // Not a check: with TAOS_NOTES_SHOTS=<folder> it writes pictures of the form, the conflict and the questions.
    void pictures()
    {
        const QString out = qEnvironmentVariable("TAOS_NOTES_SHOTS");
        if (out.isEmpty())
            return;
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT");
        QQmlPropertyMap light;      // the light colours of the taOS theme; with no style the kit draws its dark
        const std::pair<const char *, const char *> colours[] = {
            {"ground", "#F6F7F9"}, {"surface", "#FFFFFF"}, {"raised", "#ECEEF2"}, {"text", "#1A1D23"}, {"textSecondary", "#5A6270"},
            {"textTertiary", "#6A7280"}, {"accent", "#2F6FDB"}, {"accentText", "#FFFFFF"}, {"focusRing", "#2F6FDB"},
            {"danger", "#C44A42"}, {"warning", "#B07A1A"}, {"ok", "#1E8E54"}, {"live", "#2F6FDB"}, {"hairline", "#14000000"},
            {"stroke", "#14000000"}, {"scrim", "#331A1D23"}, {"scrollbar", "#401A1D23"}, {"selection", "#292F6FDB"},
            {"series1", "#2F6FDB"}, {"series2", "#801A1D23"}, {"track", "#141A1D23"}, {"glassTint", "#85FFFFFF"},
            {"glassStroke", "#3D1A1D23"}, {"glassVeil", "#40FFFFFF"}, {"glassHighlight", "#38FFFFFF"}};
        for (const auto &[name, value] : colours)
            light.insert(QString::fromLatin1(name), QColor(QString::fromLatin1(value)));
        light.insert(u"dark"_s, false);
        light.insert(u"blurRadius"_s, 64.0);
        light.insert(u"reduceMotion"_s, true);
        light.insert(u"windowButtons"_s, u"left"_s);
        if (variant == u"light"_s)
            m_host->setStyle(&light);
        const auto plain = qScopeGuard([&] { m_host->unload(); m_host->setStyle(nullptr); });
        for (const QSize size : {QSize(1280, 820), QSize(390, 844)}) {
            init();
            QQuickWindow *w = editing(u"Bring the tent, the big one.\n\nAsk Sam about the car on Friday."_s);
            QVERIFY(w);
            w->resize(size);
            const auto shot = [&](const QString &name) {
                QTest::qWait(700);
                w->grabWindow().save(u"%1/%2-%3-%4.png"_s.arg(out, name, QString::number(size.width()), variant));
            };
            shot(u"form"_s);
            QMetaObject::invokeMethod(objNamed(w, u"notesEngine"_s), "leave");
            QVERIFY(asks(w, u"leave"_s));
            shot(u"leave"_s);
            QVERIFY(press(w, u"noteLeaveStay"_s));
            changeElsewhere(u"Weekend trip, new plan"_s, u"No tent, we booked a cabin.\nThe car is fixed.\n"_s.repeated(8), 2000);
            QVERIFY(press(w, u"saveNoteButton"_s));
            QVERIFY(waitFor([&] { return shown(w, u"noteConflictBox"_s) != nullptr; }));
            shot(u"conflict"_s);
            if (size.width() > 1000) {
                w->resize(800, 700);
                shot(u"conflict-small"_s);
            }
            QVERIFY(toProject(w, u"prj-site"_s));
            QVERIFY(asks(w, u"project"_s));
            QVERIFY(press(w, u"noteLeaveSave"_s));
            QVERIFY(waitFor([&] { return shown(w, u"noteLeaveError"_s) != nullptr; }));
            shot(u"project"_s);
        }
    }

    void the_preview_is_plain_words_data()
    {
        QTest::addColumn<QString>("body");
        QTest::addColumn<QString>("words");
        QTest::newRow("heading") << u"# Plan for **May**"_s << u"Plan for May"_s;
        QTest::newRow("snake_case") << u"set max_open_files and __init__ first"_s << u"set max_open_files and init first"_s;
        QTest::newRow("sum") << u"2 * 3 * 4 = 24"_s << u"2 * 3 * 4 = 24"_s;
        QTest::newRow("link") << u"see [the page](https://example.test/a_b)"_s << u"see the page"_s;
        QTest::newRow("task") << u"- [x] buy milk"_s << u"buy milk"_s;
        QTest::newRow("quote") << u"> > said *so*"_s << u"said so"_s;
        QTest::newRow("rule first") << u"---\n\n```\n`code` line"_s << u"code line"_s;
        QTest::newRow("nothing") << u"\n---\n"_s << QString();
    }
    void the_preview_is_plain_words()
    {
        QFETCH(QString, body);
        QFETCH(QString, words);
        QCOMPARE(Taos::ProjectsApp::notePreview(body), words);
    }
};

QTEST_MAIN(TstProjectsNotesEdit)
#include "tst_projects_notes_edit.moc"

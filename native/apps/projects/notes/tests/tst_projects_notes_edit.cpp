// SPDX-License-Identifier: AGPL-3.0-or-later
// Text a person wrote is never lost: a failed save, a change made elsewhere, leaving, changing project, closing, signing out.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QQmlEngine>
#include <QQuickWindow>
#include <QTemporaryDir>

#include "apphost.h"
#include "notedraft.h"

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
        QVERIFY2(!shown(w, u"saveNoteButton"_s)->isEnabled(), "Save would write over their text without a choice");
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
        QTest::keyClicks(w, u"x"_s);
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

    void signing_out_leaves_nothing_behind()
    {
        const QString secret = u"only-in-memory-4711"_s;
        QQuickWindow *w = editing(secret);
        QVERIFY(w);
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return !objNamed(w, u"notesEngine"_s); }));
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files)) {
            QFile file(m_cache.path() + u'/' + f);
            QVERIFY(file.open(QIODevice::ReadOnly));
            QVERIFY2(!file.readAll().contains(secret.toUtf8()), qPrintable(f));
        }
        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QVERIFY(m_host->waitSignedIn());
        QVERIFY(waitFor([&] { return w->findChild<QObject *>(u"engine"_s)->property("state").toString() == u"ready"_s; }, 15000));
        pick(w, u"notes"_s);
        QVERIFY(waitFor([&] { return objNamed(w, u"notesEngine"_s) != nullptr; }));
        QVERIFY(!objNamed(w, u"notesEngine"_s)->property("draftOpen").toBool());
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

// SPDX-License-Identifier: AGPL-3.0-or-later
// Notes edit safety: failed save keeps the draft, conflict shows both, leaving asks, project switch asks.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QQmlEngine>
#include <QQuickWindow>
#include <QTemporaryDir>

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
    void failNext(int status, const QString &error)
    {
        control({{u"notes"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, status}, {u"error"_s, error}, {u"path"_s, u"/notes"_s}}}}}});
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
        failNext(500, QString(u"disk I/O error"_s));
        QQuickItem *save = steady(w, u"saveNoteButton"_s);
        QVERIFY(save);
        clickItem(w, save);
        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/notes"_s) >= 1; }, 8000));
        QTest::qWait(500);
        QVERIFY2(shown(w, u"noteTitleField"_s), "form closed after failed save");
        QCOMPARE(fieldText(w, u"noteTitleField"_s), u"Draft title"_s);
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"Draft body that must stay"_s);
        QQuickItem *err = shown(w, u"noteFormError"_s);
        QVERIFY2(err, "no error shown");
        QVERIFY(err->property("text").toString().contains(u"not saved"_s, Qt::CaseInsensitive));
        // Try again works.
        clickItem(w, steady(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return noteIds(w).size() == 1; }, 8000));
        QVERIFY(shown(w, u"noteTitleField"_s) == nullptr);
    }

    void changed_elsewhere_shows_both()
    {
        addNotes({QJsonObject{{u"title"_s, u"Original"_s}, {u"body"_s, u"server version"_s}, {u"updated_at"_s, 1000.0}}});
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(openForEdit(w, u"noteRow-note-0001"_s));
        QQuickItem *body = shown(w, u"noteBodyField"_s);
        QVERIFY(body);
        body->setProperty("text", u"my local version"_s);
        // Simulate someone else changing it on the controller.
        control({{u"notes"_s, QJsonObject{{u"replace"_s, QJsonObject{{u"id"_s, u"note-0001"_s}, {u"title"_s, u"Their title"_s}, {u"body"_s, u"their version"_s}, {u"updated_at"_s, 2000.0}}}}}});
        clickItem(w, steady(w, u"saveNoteButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"noteConflictBox"_s) != nullptr; }, 8000));
        // My draft is still there.
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"my local version"_s);
        // Their version is visible.
        QVERIFY(withText(w, u"Their title"_s) || withText(w, u"their version"_s) || shown(w, u"noteConflictTheirs"_s));
        // Keep mine saves my version.
        clickItem(w, steady(w, u"noteConflictKeepMine"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/notes/"_s) >= 1; }, 8000));
        QVERIFY(waitFor([&] { return shown(w, u"noteConflictBox"_s) == nullptr; }, 8000));
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyField"_s) == nullptr; }, 8000));
        // The saved body is mine.
        const QJsonArray patches = [&] {
            QJsonArray out;
            for (const QJsonValue &v : noteReqs()) {
                const QJsonObject o = v.toObject();
                if (o.value(u"method"_s).toString() == u"PATCH"_s)
                    out << o;
            }
            return out;
        }();
        QVERIFY(!patches.isEmpty());
        QCOMPARE(patches.last().toObject().value(u"body"_s).toObject().value(u"body"_s).toString(), u"my local version"_s);
    }

    void leaving_with_unsaved_text_asks()
    {
        addNotes({QJsonObject{{u"title"_s, u"Note A"_s}, {u"body"_s, u"aaa"_s}, {u"updated_at"_s, 1000.0}},
                  QJsonObject{{u"title"_s, u"Note B"_s}, {u"body"_s, u"bbb"_s}, {u"updated_at"_s, 900.0}}});
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(openForEdit(w, u"noteRow-note-0001"_s));
        QQuickItem *body = shown(w, u"noteBodyField"_s);
        QVERIFY(body);
        body->setProperty("text", u"changed but not saved"_s);
        QVERIFY(waitFor([&] {
            QObject *tab = objNamed(w, u"notesTab"_s);
            return tab && tab->property("dirty").toBool();
        }, 2000));
        // Try to open another note.
        QQuickItem *row2 = steady(w, u"noteRow-note-0002"_s);
        QVERIFY2(row2, "second row not found");
        clickItem(w, row2);
        // Must ask.
        QObject *dlg = objNamed(w, u"noteLeaveDialog"_s);
        QVERIFY2(waitFor([&] { dlg = objNamed(w, u"noteLeaveDialog"_s); return dlg && dlg->property("visible").toBool(); }, 4000), "no leave confirmation shown");
        // Stay keeps editing.
        clickItem(w, steady(w, u"noteLeaveStay"_s));
        QVERIFY(waitFor([&] { return dlg && !dlg->property("visible").toBool(); }, 4000));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"changed but not saved"_s);
        // Try again, discard.
        clickItem(w, steady(w, u"noteRow-note-0002"_s));
        QVERIFY(waitFor([&] { return dlg && dlg->property("visible").toBool(); }, 4000));
        clickItem(w, steady(w, u"noteLeaveDiscard"_s));
        QVERIFY(waitFor([&] { return dlg && !dlg->property("visible").toBool(); }, 4000));
        QVERIFY(waitFor([&] { return shown(w, u"noteBodyField"_s) == nullptr; }, 4000));
        // Now viewing note B.
        QVERIFY(withText(w, u"Note B"_s));
    }

    void a_project_switch_asks()
    {
        addNotes({QJsonObject{{u"title"_s, u"taOS note"_s}, {u"body"_s, u"a"_s}}});
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(startNew(w, u"Unsaved"_s, u"draft in taos"_s));
        // Switch project.
        selectProject(w, u"prj-site"_s);
        // A prompt is shown because the draft is dirty.
        QObject *dlg = objNamed(w, u"noteLeaveDialog"_s);
        QVERIFY2(waitFor([&] { dlg = objNamed(w, u"noteLeaveDialog"_s); return dlg && dlg->property("visible").toBool(); }, 4000),
                 "no leave confirmation shown on project switch");
        // Discard drops the old project's draft; the new project must not get it saved.
        clickItem(w, steady(w, u"noteLeaveDiscard"_s));
        QVERIFY(waitFor([&] { return dlg && !dlg->property("visible").toBool(); }, 4000));
        QVERIFY2(!shown(w, u"noteTitleField"_s), "old draft still open after discard");
        QCOMPARE(countMethod(u"POST"_s, u"/api/projects/prj-site/notes"_s), 0);
    }

    void opening_another_note_with_a_draft_asks()
    {
        addNotes({QJsonObject{{u"title"_s, u"First"_s}, {u"body"_s, u"one"_s}, {u"updated_at"_s, 1000.0}},
                  QJsonObject{{u"title"_s, u"Second"_s}, {u"body"_s, u"two"_s}, {u"updated_at"_s, 900.0}}});
        QQuickWindow *w = openTab();
        QVERIFY2(w, "notes tab did not open");
        QVERIFY(openForEdit(w, u"noteRow-note-0001"_s));
        QQuickItem *body = shown(w, u"noteBodyField"_s);
        QVERIFY(body);
        body->setProperty("text", u"unsaved edit"_s);
        QVERIFY(waitFor([&] {
            QObject *tab = objNamed(w, u"notesTab"_s);
            return tab && tab->property("dirty").toBool();
        }, 2000));
        QQuickItem *row2 = steady(w, u"noteRow-note-0002"_s);
        QVERIFY2(row2, "second row not found");
        clickItem(w, row2);
        QObject *dlg = objNamed(w, u"noteLeaveDialog"_s);
        QVERIFY2(waitFor([&] { dlg = objNamed(w, u"noteLeaveDialog"_s); return dlg && dlg->property("visible").toBool(); }, 4000), "no leave confirmation shown");
        clickItem(w, steady(w, u"noteLeaveStay"_s));
        QVERIFY(waitFor([&] { return dlg && !dlg->property("visible").toBool(); }, 4000));
        QCOMPARE(fieldText(w, u"noteBodyField"_s), u"unsaved edit"_s);
    }
};

QTEST_MAIN(TstProjectsNotesEdit)
#include "tst_projects_notes_edit.moc"

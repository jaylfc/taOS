// SPDX-License-Identifier: AGPL-3.0-or-later
// The Notes tab of the Projects app, loaded in an offscreen engine against the fake controller
// (tests/fake_notes.py mirrors routes/project_notes.py): notes list by last change, create, delete
// with confirmation and a final warning, raw HTML rendered as text, and late answers dropped.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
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
QObject *objNamed(QQuickWindow *w, const QString &name) { return w->findChild<QObject *>(name, Qt::FindChildrenRecursively); }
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
} // namespace

class TstProjectsNotes : public QObject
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
        // switch to notes tab
        QQuickItem *tab = nullptr;
        if (!waitFor([&] { tab = shown(w, u"tab-notes"_s); return tab != nullptr; }, 8000))
            return nullptr;
        clickItem(w, tab);
        if (!waitFor([&] { auto *p = objNamed(w, u"notesTab"_s); return p && p->property("visible").toBool(); }, 8000))
            return nullptr;
        return w;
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

    void lists_by_last_change()
    {
        // seed two notes with different updated_at ordering via fake: create then patch to bump
        httpRaw(m_port, "POST", "/api/projects/prj-taos/notes",
                QJsonDocument(QJsonObject{{u"title"_s, u"Older"_s}, {u"body"_s, u"old body"_s}}).toJson(QJsonDocument::Compact));
        QTest::qWait(30);
        httpRaw(m_port, "POST", "/api/projects/prj-taos/notes",
                QJsonDocument(QJsonObject{{u"title"_s, u"Newer"_s}, {u"body"_s, u"new body"_s}}).toJson(QJsonDocument::Compact));
        // bump "Older" so it becomes most recent
        QTest::qWait(30);
        httpRaw(m_port, "PATCH", "/api/projects/prj-taos/notes/note-0001",
                QJsonDocument(QJsonObject{{u"body"_s, u"old body updated"_s}}).toJson(QJsonDocument::Compact));

        QQuickWindow *w = openTab(1280, 820);
        QVERIFY2(w, "notes tab did not open");
        QObject *eng = objNamed(w, u"notesEngine"_s);
        QVERIFY2(eng, "notes engine missing");
        QVERIFY(waitFor([&] { return eng->property("state").toString() == u"ready"_s; }, 8000));
        const QStringList ids = noteIds(w);
        QVERIFY2(ids.size() >= 2, qPrintable(QString::number(ids.size())));
        QCOMPARE(ids.first(), u"note-0001"_s); // bumped last -> first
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
        httpRaw(m_port, "POST", "/api/projects/prj-taos/notes",
                QJsonDocument(QJsonObject{{u"title"_s, u"Delete me"_s}, {u"body"_s, u"bye"_s}}).toJson(QJsonDocument::Compact));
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
        httpRaw(m_port, "POST", "/api/projects/prj-taos/notes",
                QJsonDocument(QJsonObject{{u"title"_s, u"HTML test"_s}, {u"body"_s, u"<b>bold</b> & <img src=x onerror=alert(1)>"_s}}).toJson(QJsonDocument::Compact));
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
        QVERIFY2(rendered.contains(u"&lt;b&gt;"_s) || rendered.contains(u"<b>bold</b>"_s),
                 qPrintable(rendered));
        QVERIFY2(!rendered.contains(u"<img"_s) || rendered.contains(u"&lt;img"_s),
                 qPrintable(rendered));
        // the text content should be visible
        QVERIFY2(rendered.contains(u"bold"_s), qPrintable(rendered));
    }

    void a_late_answer_is_dropped()
    {
        // seed one initial note
        httpRaw(m_port, "POST", "/api/projects/prj-taos/notes",
                QJsonDocument(QJsonObject{{u"title"_s, u"First"_s}, {u"body"_s, u"one"_s}}).toJson(QJsonDocument::Compact));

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
        httpRaw(m_port, "POST", "/api/projects/prj-taos/notes",
                QJsonDocument(QJsonObject{{u"title"_s, u"Second"_s}, {u"body"_s, u"two"_s}}).toJson(QJsonDocument::Compact));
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
};

QTEST_MAIN(TstProjectsNotes)
#include "tst_projects_notes.moc"

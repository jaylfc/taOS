// SPDX-License-Identifier: AGPL-3.0-or-later
// Putting files into a project (the Files tab's upload part) against the fake controller (tests/fake_files.py):
// one file at a time in order, a name that exists asks first, Keep both finds a free name, Cancel and Try again act
// on their own row, dropped folders are refused, a folder that cannot be listed sends nothing, no client sends
// nothing, leaving the tab keeps going and signing out stops. Most steps go through the real page.
// With TAOS_FILES_SHOTS=<dir> some steps are also saved as pictures (TAOS_THEME_VARIANT picks dark or light).
#include <QAbstractItemModel>
#include <QDir>
#include <QMimeData>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

class TstProjectsFilesUpload : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;
    QTemporaryDir m_local;   // the person's own files
    int m_seen = 0;          // files requests made before the step began

    void control(const QJsonObject &files)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(QJsonObject{{u"files"_s, files}}).toJson(QJsonDocument::Compact));
    }
    QJsonObject stats() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})); }
    QStringList uploaded()
    {
        QStringList out;
        for (const QJsonValue &v : stats().value(u"uploads"_s).toArray())
            out << v.toObject().value(u"path"_s).toString();
        return out;
    }
    // the files requests since the step began: "GET <folder>" is a listing, "POST <folder>" an upload
    QStringList traffic()
    {
        QStringList out;
        const QJsonArray all = stats().value(u"files_reqs"_s).toArray();
        for (qsizetype i = m_seen; i < all.size(); ++i) {
            const QJsonObject r = all.at(i).toObject();
            const QString path = r.value(u"path"_s).toString();
            const QString folder = r.value(u"query"_s).toObject().value(u"path"_s).toString();
            if (path == u"/api/projects/taos/files"_s && r.value(u"method"_s).toString() == u"GET"_s)
                out << u"GET "_s + folder;
            else if (path == u"/api/projects/taos/files/upload"_s)
                out << u"POST "_s + folder;
        }
        return out;
    }
    void mark() { m_seen = int(stats().value(u"files_reqs"_s).toArray().size()); }
    QString local(const QString &name, const QByteArray &text = "hello")
    {
        const QString p = m_local.path() + u'/' + name;
        QFile f(p);
        if (f.open(QIODevice::WriteOnly))
            f.write(text);
        return p;
    }
    static QObject *named(QQuickWindow *w, const QString &n)
    {
        return w->objectName() == n ? w : w->findChild<QObject *>(n, Qt::FindChildrenRecursively);
    }
    static QObject *files(QQuickWindow *w)
    {
        QQuickItem *tab = byName(w, u"filesTab"_s);
        return tab ? tab->findChild<QObject *>(u"filesEngine"_s) : nullptr;
    }
    static QStringList names(QQuickWindow *w) { return files(w) ? files(w)->property("names").toStringList() : QStringList(); }
    static QObject *uploads(QQuickWindow *w)
    {
        QQuickItem *area = byName(w, u"uploadArea"_s);
        return area ? area->property("uploads").value<QObject *>() : nullptr;
    }
    static QAbstractItemModel *rows(QQuickWindow *w)
    {
        QObject *u = uploads(w);
        return u ? u->property("rows").value<QAbstractItemModel *>() : nullptr;
    }
    // a row's state in the queue (waiting, checking, asking, sending, done, failed, cancelled, skipped), "" if none
    static QString stateOf(QQuickWindow *w, const QString &name)
    {
        QAbstractItemModel *m = rows(w);
        if (!m)
            return {};
        const int nameRole = m->roleNames().key("name", -1), stateRole = m->roleNames().key("state", -1);
        for (int i = 0; i < m->rowCount(); ++i)
            if (m->index(i, 0).data(nameRole).toString() == name)
                return m->index(i, 0).data(stateRole).toString();
        return {};
    }
    // what the picker hands over: the urls of the person's files
    static bool pick(QQuickWindow *w, const QStringList &paths)
    {
        QQuickItem *area = byName(w, u"uploadArea"_s);
        if (!area)
            return false;
        QVariantList urls;
        for (const QString &p : paths)
            urls << QUrl::fromLocalFile(p);
        return QMetaObject::invokeMethod(area, "add", Q_ARG(QVariant, QVariant(urls)));
    }
    static void dragOver(QQuickWindow *w, QMimeData *data, QPoint at)
    {
        QDragEnterEvent enter(QPointF(at), Qt::CopyAction, data, Qt::LeftButton, {});
        QCoreApplication::sendEvent(w, &enter);
        QDragMoveEvent move(QPointF(at), Qt::CopyAction, data, Qt::LeftButton, {});
        QCoreApplication::sendEvent(w, &move);
    }
    static void dropAt(QQuickWindow *w, QMimeData *data, QPoint at)
    {
        QDropEvent dropped(QPointF(at), Qt::CopyAction, data, Qt::LeftButton, {});
        QCoreApplication::sendEvent(w, &dropped);
    }
    static bool tab(QQuickWindow *w, const QString &id)
    {
        return QMetaObject::invokeMethod(named(w, u"tabRegistry"_s), "pick", Q_ARG(QVariant, id));
    }
    QQuickWindow *openFiles(int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = named(w, u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000))
            return nullptr;
        if (!waitFor([&] { return named(w, u"tabRegistry"_s)->property("ids").toStringList().contains(u"files"_s); }))
            return nullptr;
        tab(w, u"files"_s);
        if (!waitFor([&] { return files(w) && files(w)->property("state").toString() == u"ready"_s && names(w).contains(u"reports"_s); }))
            return nullptr;
        QTest::qWait(200);
        mark();
        return w;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_FILES_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u'-' + qEnvironmentVariable("TAOS_THEME_VARIANT", u"default"_s) + u".png"_s);
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
        QVERIFY(m_local.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        m_port = quint16(m_fake->url().port());
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void init()
    {
        httpRaw(m_port, "POST", "/__fake/projects", R"({"seed":true})");
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void files_go_one_at_a_time_in_order()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        QVERIFY(steady(w, {u"filesUpload"_s}));        // the button is there before anything is queued
        QVERIFY(!shown(w, u"transferBar"_s));          // the bar only shows with rows
        shot(w, u"upload-idle-1280"_s);
        QVERIFY(pick(w, {local(u"a.txt"_s, "one"), local(u"b.txt"_s, "two"), local(u"my 100% plan.txt"_s, "three")}));
        QVERIFY(steady(w, {u"transferBar"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"my 100% plan.txt"_s) == u"done"_s; }, 15000));
        QCOMPARE(uploaded(), (QStringList{u"a.txt"_s, u"b.txt"_s, u"my 100% plan.txt"_s}));
        // each file is its own listing and then its own send, never two at once
        QCOMPARE(traffic(), (QStringList{u"GET "_s, u"POST "_s, u"GET "_s, u"POST "_s, u"GET "_s, u"POST "_s}));
        QCOMPARE(stateOf(w, u"a.txt"_s), u"done"_s);
        QVERIFY(waitFor([&] { return names(w).contains(u"my 100% plan.txt"_s); }));   // the live list shows them
        QQuickItem *row = steady(w, {u"transfer-a.txt"_s});
        QVERIFY(row);
        QVERIFY2(row->property("detail").toString().contains(u"Done"_s), qPrintable(row->property("detail").toString()));
        shot(w, u"upload-done-1280"_s);
    }

    void an_existing_name_asks_before_anything_is_sent()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        QVERIFY(pick(w, {local(u"notes.txt"_s, "mine")}));
        QVERIFY(steady(w, {u"uploadAsk"_s}));
        QCOMPARE(stateOf(w, u"notes.txt"_s), u"asking"_s);
        QVERIFY(uploaded().isEmpty());
        shot(w, u"upload-ask-1280"_s);
        clickItem(w, steady(w, {u"uploadSkip"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"notes.txt"_s) == u"skipped"_s; }));
        QTest::qWait(300);
        QVERIFY(uploaded().isEmpty());
        // Replace sends it under its own name
        QVERIFY(pick(w, {local(u"notes.txt"_s, "mine")}));
        clickItem(w, steady(w, {u"uploadReplace"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"notes.txt"_s) == u"done"_s; }));
        QCOMPARE(uploaded(), QStringList{u"notes.txt"_s});
        // Escape is Skip
        QVERIFY(pick(w, {local(u"README.md"_s, "mine")}));
        QVERIFY(steady(w, {u"uploadAsk"_s}));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return stateOf(w, u"README.md"_s) == u"skipped"_s; }));
        QCOMPARE(uploaded(), QStringList{u"notes.txt"_s});
    }

    void keep_both_sends_a_free_name()
    {
        control({{u"add"_s, QJsonObject{{u"notes (2).txt"_s, u"second"_s}}}});
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        QVERIFY(waitFor([&] { return names(w).contains(u"notes (2).txt"_s); }));
        mark();
        QVERIFY(pick(w, {local(u"notes.txt"_s, "mine")}));
        clickItem(w, steady(w, {u"uploadKeepBoth"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"notes.txt"_s) == u"done"_s; }));
        QCOMPARE(uploaded(), QStringList{u"notes (3).txt"_s});
        QVERIFY(waitFor([&] { return names(w).contains(u"notes (3).txt"_s); }));
        QVERIFY(names(w).contains(u"notes.txt"_s));
        QCOMPARE(traffic(), (QStringList{u"GET "_s, u"POST "_s}));   // listed once, sent once
    }

    void cancel_and_retry()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        // the first one's listing is slow, so it is the running one for a while
        control({{u"delay"_s, QJsonObject{{u"path"_s, u""_s}, {u"ms"_s, 1500}}}});
        QVERIFY(pick(w, {local(u"a.txt"_s), local(u"b.txt"_s), local(u"c.txt"_s)}));
        QVERIFY(waitFor([&] { return stateOf(w, u"a.txt"_s) == u"checking"_s; }));
        // Cancel on a waiting row changes that row only
        clickItem(w, steady(w, {u"transferCancel-c.txt"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"c.txt"_s) == u"cancelled"_s; }));
        QCOMPARE(stateOf(w, u"a.txt"_s), u"checking"_s);
        // Cancel on the running row stops its request at once and the next one starts
        clickItem(w, steady(w, {u"transferCancel-a.txt"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"a.txt"_s) == u"cancelled"_s; }, 1000));
        QVERIFY(waitFor([&] { return stateOf(w, u"b.txt"_s) == u"done"_s; }));
        QTest::qWait(1600);
        QCOMPARE(uploaded(), QStringList{u"b.txt"_s});
        QCOMPARE(stateOf(w, u"a.txt"_s), u"cancelled"_s);
        shot(w, u"upload-cancelled-1280"_s);
        // Try again on its row sends it
        clickItem(w, steady(w, {u"transferRetry-a.txt"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"a.txt"_s) == u"done"_s; }));
        QCOMPARE(uploaded(), (QStringList{u"b.txt"_s, u"a.txt"_s}));
        QCOMPARE(stateOf(w, u"c.txt"_s), u"cancelled"_s);
        // a send that fails says so and can be tried again
        control({{u"upload_fail"_s, true}});
        QVERIFY(pick(w, {local(u"d.txt"_s)}));
        QVERIFY(waitFor([&] { return stateOf(w, u"d.txt"_s) == u"failed"_s; }));
        QQuickItem *retry = steady(w, {u"transferRetry-d.txt"_s});
        QVERIFY(retry);
        shot(w, u"upload-failed-1280"_s);
        control({{u"upload_fail"_s, false}});
        clickItem(w, retry);
        QVERIFY(waitFor([&] { return stateOf(w, u"d.txt"_s) == u"done"_s; }));
        // finished rows can be cleared, and then the bar goes
        clickItem(w, steady(w, {u"transferClear"_s}));
        QVERIFY(waitFor([&] { return rows(w)->rowCount() == 0 && !shown(w, u"transferBar"_s); }));
    }

    void a_dropped_folder_is_refused()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        QDir(m_local.path()).mkpath(u"pics"_s);
        // a folder and a file dropped on the list: the file goes in, the folder is refused in words
        QQuickItem *onList = steady(w, {u"fileRow-notes.txt"_s});
        QVERIFY(onList);
        QMimeData both;
        both.setUrls({QUrl::fromLocalFile(m_local.path() + u"/pics"_s), QUrl::fromLocalFile(local(u"drop.txt"_s))});
        dragOver(w, &both, centre(onList));
        QVERIFY(waitFor([&] { return shown(w, u"dropTarget-list"_s) != nullptr; }));
        shot(w, u"upload-drop-list-1280"_s);
        dropAt(w, &both, centre(onList));
        QVERIFY(waitFor([&] { return stateOf(w, u"drop.txt"_s) == u"done"_s; }));
        QCOMPARE(stateOf(w, u"pics"_s), QString());
        QVERIFY(waitFor([&] { return files(w)->property("notice").toString().contains(u"pics"_s); }));   // said on the page
        QVERIFY(steady(w, {u"filesNotice"_s}));
        QCOMPARE(uploaded(), QStringList{u"drop.txt"_s});
        QVERIFY(!shown(w, u"dropTarget-list"_s));
        shot(w, u"upload-folder-refused-1280"_s);
        // dropped on a folder's row: it goes into that folder, and that row is marked while over it
        QQuickItem *reports = steady(w, {u"fileRow-reports"_s});
        QVERIFY(reports);
        QMimeData one;
        one.setUrls({QUrl::fromLocalFile(local(u"into.txt"_s))});
        dragOver(w, &one, centre(reports));
        QVERIFY(waitFor([&] { return shown(w, u"dropTarget-reports"_s) != nullptr; }));
        shot(w, u"upload-drop-folder-1280"_s);
        dropAt(w, &one, centre(reports));
        QVERIFY(waitFor([&] { return stateOf(w, u"into.txt"_s) == u"done"_s; }));
        QCOMPARE(uploaded(), (QStringList{u"drop.txt"_s, u"reports/into.txt"_s}));
        QVERIFY(!shown(w, u"dropTarget-reports"_s));
    }

    // second round (c): a folder that cannot be listed sends nothing; the row fails and offers Try again
    void a_folder_that_cannot_be_listed_sends_nothing()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        control({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/projects/taos/files"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        QVERIFY(pick(w, {local(u"notes.txt"_s, "would write over")}));
        QVERIFY(waitFor([&] { return stateOf(w, u"notes.txt"_s) == u"failed"_s; }));
        QTest::qWait(300);
        QVERIFY(uploaded().isEmpty());
        QCOMPARE(traffic(), QStringList{u"GET "_s});
        QQuickItem *row = steady(w, {u"transfer-notes.txt"_s});
        QVERIFY(row);
        QVERIFY2(row->property("detail").toString().contains(u"Nothing was sent"_s), qPrintable(row->property("detail").toString()));
        // Try again lists again: the name exists, so it asks
        clickItem(w, steady(w, {u"transferRetry-notes.txt"_s}));
        QVERIFY(steady(w, {u"uploadAsk"_s}));
        QVERIFY(uploaded().isEmpty());
        clickItem(w, steady(w, {u"uploadSkip"_s}));
        QVERIFY(waitFor([&] { return stateOf(w, u"notes.txt"_s) == u"skipped"_s; }));
        QVERIFY(uploaded().isEmpty());
    }

    // second round (b): with no client nothing is pretended: the row fails in plain words
    void without_a_client_the_row_fails()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        QVERIFY(uploads(w));
        Taos::Client *was = Taos::defaultClient();
        Taos::setDefaultClient(nullptr);
        pick(w, {local(u"alone.txt"_s)});
        const bool failed = waitFor([&] { return stateOf(w, u"alone.txt"_s) == u"failed"_s; }, 3000);
        Taos::setDefaultClient(was);
        QVERIFY(failed);
        QVERIFY(uploaded().isEmpty());
    }

    void leaving_the_tab_keeps_uploading()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        control({{u"delay"_s, QJsonObject{{u"path"_s, u""_s}, {u"ms"_s, 800}}}});
        QVERIFY(pick(w, {local(u"away.txt"_s)}));
        QVERIFY(waitFor([&] { return stateOf(w, u"away.txt"_s) == u"checking"_s; }));
        tab(w, u"board"_s);
        QVERIFY(waitFor([&] { return uploaded() == QStringList{u"away.txt"_s}; }));
        tab(w, u"files"_s);
        QVERIFY(waitFor([&] { return stateOf(w, u"away.txt"_s) == u"done"_s && shown(w, u"transferBar"_s); }));
    }

    void the_phone_gets_a_sheet_and_big_targets()
    {
        QQuickWindow *w = openFiles(390, 844);
        QVERIFY(w);
        QQuickItem *button = steady(w, {u"filesUpload"_s});
        QVERIFY(button);
        QVERIFY(button->height() >= 44);
        shot(w, u"upload-idle-390"_s);
        control({{u"delay"_s, QJsonObject{{u"path"_s, u""_s}, {u"ms"_s, 700}}}});
        QVERIFY(pick(w, {local(u"phone.txt"_s), local(u"notes.txt"_s)}));
        QVERIFY(waitFor([&] { return stateOf(w, u"phone.txt"_s) == u"checking"_s; }));
        QQuickItem *cancel = steady(w, {u"transferCancel-phone.txt"_s});
        QVERIFY(cancel);
        QVERIFY(cancel->height() >= 44);
        shot(w, u"upload-bar-390"_s);
        QQuickItem *ask = steady(w, {u"uploadAsk"_s});
        QVERIFY(ask);
        QQuickItem *keep = steady(w, {u"uploadKeepBoth"_s});
        QVERIFY(keep);
        QVERIFY(keep->height() >= 44);
        QVERIFY2(ask->mapToScene(QPointF(0, ask->height())).y() >= w->height() - 2, "a bottom sheet on a phone");
        shot(w, u"upload-ask-390"_s);
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return stateOf(w, u"notes.txt"_s) == u"skipped"_s; }));
        QVERIFY(w->contentItem()->childrenRect().width() <= w->width() + 1);   // no sideways scroll
    }

    // signing out stops the running upload and forgets the queue (last: it ends the session)
    void signing_out_stops_uploads()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        control({{u"delay"_s, QJsonObject{{u"path"_s, u""_s}, {u"ms"_s, 1200}}}});
        QVERIFY(pick(w, {local(u"late.txt"_s), local(u"later.txt"_s)}));
        QVERIFY(waitFor([&] { return stateOf(w, u"late.txt"_s) == u"checking"_s; }));
        QAbstractItemModel *m = rows(w);
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return m_host->session().state() == Taos::Session::SignedOut; }));
        QVERIFY(waitFor([&] { return m->rowCount() == 0; }));
        QTest::qWait(1600);
        QVERIFY(uploaded().isEmpty());
    }
};

QTEST_MAIN(TstProjectsFilesUpload)
#include "tst_projects_files_upload.moc"

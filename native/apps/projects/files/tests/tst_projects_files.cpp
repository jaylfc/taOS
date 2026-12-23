// SPDX-License-Identifier: AGPL-3.0-or-later
// The Files tab of the Projects app against the fake controller (tests/fake_files.py mirrors
// routes/project_files.py): folders first and sorting, breadcrumb and keys, the live listing, a folder that
// vanishes, late answers, no stream while the tab is away, and the slug in every route.
// With TAOS_FILES_SHOTS=<dir> some steps are also saved as pictures.
#include <QDir>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

class TstProjectsFiles : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    void control(const QJsonObject &files)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(QJsonObject{{u"files"_s, files}}).toJson(QJsonDocument::Compact));
    }
    QJsonObject stats() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})); }
    int watchOpen() { return stats().value(u"watch_open"_s).toInt(); }
    int watchTotal() { return stats().value(u"watch_total"_s).toInt(); }
    static QObject *named(QQuickWindow *w, const QString &n)
    {
        return w->objectName() == n ? w : w->findChild<QObject *>(n, Qt::FindChildrenRecursively);
    }
    static QObject *files(QQuickWindow *w)
    {
        QQuickItem *tab = byName(w, u"filesTab"_s);
        return tab ? tab->findChild<QObject *>(u"filesEngine"_s) : nullptr;
    }
    static QString str(QQuickWindow *w, const char *p) { return files(w) ? files(w)->property(p).toString() : QString(); }
    static QStringList names(QQuickWindow *w) { return files(w) ? files(w)->property("names").toStringList() : QStringList(); }
    static bool pick(QQuickWindow *w, const QString &id)
    {
        return QMetaObject::invokeMethod(named(w, u"tabRegistry"_s), "pick", Q_ARG(QVariant, id));
    }
    static void call(QQuickWindow *w, const char *method, const QString &arg)
    {
        QMetaObject::invokeMethod(files(w), method, Q_ARG(QString, arg));
    }
    QQuickWindow *open(int width = 1280, int height = 820)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = named(w, u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000))
            return nullptr;
        return w;
    }
    QQuickWindow *openFiles(int width = 1280, int height = 820)
    {
        QQuickWindow *w = open(width, height);
        if (!w || !waitFor([&] { return named(w, u"tabRegistry"_s)->property("ids").toStringList().contains(u"files"_s); }))
            return nullptr;
        pick(w, u"files"_s);
        if (!waitFor([&] { return str(w, "state") == u"ready"_s && names(w).contains(u"reports"_s); }))
            return nullptr;
        return w;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_FILES_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u".png"_s);
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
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
    void cleanup()
    {
        m_host->unload();
        QVERIFY(waitFor([&] { return watchOpen() == 0; }));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void lists_folders_first_and_sorts()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        const QStringList byName{u"assets"_s, u"big"_s, u"logs"_s, u"reports"_s, u"dump.bin"_s, u"logo.png"_s, u"notes.txt"_s, u"README.md"_s};
        QCOMPARE(names(w), byName);
        QQuickItem *row = steady(w, {u"fileRow-reports"_s});
        QVERIFY(row);
        QVERIFY2(centre(row).y() < 420, "the list starts under the breadcrumb");
        QVERIFY(waitFor([&] { return str(w, "statsText").contains(u"files"_s); }));
        shot(w, u"root"_s);
        call(w, "sortBy", u"size"_s);   // largest first, folders still on top
        QCOMPARE(names(w).at(4), u"dump.bin"_s);
        QVERIFY(!names(w).mid(0, 4).contains(u"dump.bin"_s));
        call(w, "sortBy", u"date"_s);   // newest first: README.md was written last
        QCOMPARE(names(w).at(4), u"README.md"_s);
        call(w, "sortBy", u"name"_s);
        QCOMPARE(names(w), byName);
        call(w, "sortBy", u"name"_s);   // again: the other way round
        QCOMPARE(names(w).mid(0, 4), (QStringList{u"reports"_s, u"logs"_s, u"big"_s, u"assets"_s}));
        // unknown totals are said to be unknown, never zero
        control({{u"unknown_stats"_s, true}, {u"add"_s, QJsonObject{{u"later.txt"_s, u"x"_s}}}});
        QVERIFY(waitFor([&] { return str(w, "statsText").contains(u"unknown"_s); }));
    }

    void breadcrumb_and_enter_and_backspace_navigate()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        QVERIFY(steady(w, {u"fileRow-reports"_s}));
        // keys: down to "reports" (the fourth row), Return opens it
        QMetaObject::invokeMethod(byName(w, u"filesList"_s), "forceActiveFocus");
        for (int i = 0; i < 4; ++i)
            QTest::keyClick(w, Qt::Key_Down);
        QCOMPARE(str(w, "selectedName"), u"reports"_s);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return str(w, "path") == u"reports"_s && names(w).contains(u"weekly.md"_s); }));
        QCOMPARE(names(w).at(0), u"archive"_s);
        QVERIFY(shown(w, u"crumb-reports"_s));
        shot(w, u"reports"_s);
        QTest::keyClick(w, Qt::Key_Backspace);
        QVERIFY(waitFor([&] { return str(w, "path").isEmpty() && names(w).contains(u"reports"_s); }));
        QCOMPARE(str(w, "selectedName"), u"reports"_s);   // back where the person was
        // the pointer: a click opens a folder, the breadcrumb goes back
        clickItem(w, steady(w, {u"fileRow-reports"_s}));
        QVERIFY(waitFor([&] { return names(w).contains(u"archive"_s); }));
        clickItem(w, steady(w, {u"fileRow-archive"_s}));
        QVERIFY(waitFor([&] { return str(w, "path") == u"reports/archive"_s && names(w) == QStringList{u"old.md"_s}; }));
        clickItem(w, steady(w, {u"crumb-root"_s}));
        QVERIFY(waitFor([&] { return str(w, "path").isEmpty() && names(w).contains(u"reports"_s); }));
        // opening a picture has no reader yet: it says so
        clickItem(w, steady(w, {u"fileRow-logo.png"_s}));
        QVERIFY(waitFor([&] { return str(w, "notice").contains(u"later"_s); }));
        QCOMPARE(str(w, "path"), QString());
        // --file starts in the file's folder with it selected
        g_currentContext->announceActivation({u"taos-projects"_s, u"--file"_s, u"reports/figures.csv"_s});
        QVERIFY(waitFor([&] { return str(w, "path") == u"reports"_s && str(w, "selectedName") == u"figures.csv"_s; }));
    }

    void a_live_listing_replaces_rows_and_keeps_selection()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        call(w, "openFolder", u"logs"_s);
        QVERIFY(waitFor([&] { return names(w).size() == 200 && watchOpen() == 1; }));
        call(w, "select", u"run-150.log"_s);
        QQuickItem *list = byName(w, u"filesList"_s);
        QVERIFY(waitFor([&] { return list->property("contentHeight").toReal() > list->height() * 3; }));
        list->setProperty("contentY", 1500);
        QTest::qWait(100);
        const qreal y = list->property("contentY").toReal();
        QVERIFY(y > 1000);
        control({{u"add"_s, QJsonObject{{u"logs/zz-new.log"_s, u"new"_s}}}});
        QVERIFY(waitFor([&] { return names(w).size() == 201; }));
        QCOMPARE(str(w, "selectedName"), u"run-150.log"_s);
        QCOMPARE(list->property("contentY").toReal(), y);
        control({{u"remove"_s, u"logs/zz-new.log"_s}});
        QVERIFY(waitFor([&] { return names(w).size() == 200; }));
        // a dropped stream comes back and the folder is listed again
        const int before = watchTotal();
        control({{u"drop_watch"_s, true}, {u"add"_s, QJsonObject{{u"logs/after-drop.log"_s, u"x"_s}}}});
        QVERIFY(waitFor([&] { return watchTotal() > before && names(w).contains(u"after-drop.log"_s); }));
        // the selected file goes away: nothing is selected
        control({{u"remove"_s, u"logs/run-150.log"_s}});
        QVERIFY(waitFor([&] { return str(w, "selectedName").isEmpty(); }));
    }

    void a_vanished_folder_goes_up_and_says_so()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        call(w, "openFolder", u"reports/archive"_s);
        QVERIFY(waitFor([&] { return names(w) == QStringList{u"old.md"_s} && watchOpen() == 1; }));
        control({{u"remove"_s, u"reports"_s}});
        QVERIFY(waitFor([&] { return str(w, "path").isEmpty() && names(w).contains(u"logs"_s); }));
        QVERIFY(str(w, "notice").contains(u"archive"_s));
        QCOMPARE(str(w, "state"), u"ready"_s);
        QVERIFY(waitFor([&] { return shown(w, u"filesNotice"_s) != nullptr; }));   // it slides in
        shot(w, u"vanished"_s);
        QTest::qWait(500);
        const int total = watchTotal();
        QTest::qWait(700);
        QCOMPARE(watchTotal(), total);   // it does not keep asking for the folder that is gone
    }

    void a_late_listing_is_dropped()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        control({{u"delay"_s, QJsonObject{{u"path"_s, u"reports"_s}, {u"ms"_s, 900}}}});
        call(w, "openFolder", u"reports"_s);
        QTest::qWait(80);
        call(w, "openFolder", u""_s);
        QTest::qWait(1400);
        QCOMPARE(str(w, "path"), QString());
        QVERIFY(names(w).contains(u"logs"_s));
        QVERIFY(!names(w).contains(u"weekly.md"_s));
        // an old answer about the same folder does not undo a newer live listing
        control({{u"delay"_s, QJsonObject{{u"path"_s, u"reports"_s}, {u"ms"_s, 900}}}});
        call(w, "openFolder", u"reports"_s);
        QVERIFY(waitFor([&] { return names(w).contains(u"weekly.md"_s); }, 700));   // the stream is first
        control({{u"add"_s, QJsonObject{{u"reports/newest.md"_s, u"n"_s}}}});
        QVERIFY(waitFor([&] { return names(w).contains(u"newest.md"_s); }));
        QTest::qWait(1400);
        QVERIFY(names(w).contains(u"newest.md"_s));
        // and another project's folder starts at its own root
        QMetaObject::invokeMethod(named(w, u"engine"_s), "selectProject", Q_ARG(QString, u"prj-empty"_s));
        QVERIFY(waitFor([&] { return named(w, u"projectContext"_s)->property("slug").toString() == u"scratch"_s; }));
        pick(w, u"files"_s);
        QVERIFY(waitFor([&] { return str(w, "state") == u"ready"_s && str(w, "path").isEmpty() && names(w).isEmpty(); }));
        QVERIFY(shown(w, u"filesEmpty"_s));
        shot(w, u"empty"_s);
    }

    void no_stream_while_not_active()
    {
        QQuickWindow *w = open();
        QVERIFY(w);
        QTest::qWait(400);
        QCOMPARE(watchTotal(), 0);
        QCOMPARE(stats().value(u"files_reqs"_s).toArray().size(), 0);
        pick(w, u"files"_s);
        QVERIFY(waitFor([&] { return watchOpen() == 1; }));
        pick(w, u"board"_s);
        QVERIFY(waitFor([&] { return watchOpen() == 0; }));
        const int asked = stats().value(u"files_reqs"_s).toArray().size();
        control({{u"add"_s, QJsonObject{{u"while-away.txt"_s, u"x"_s}}}});
        QTest::qWait(400);
        QCOMPARE(stats().value(u"files_reqs"_s).toArray().size(), asked);
        pick(w, u"files"_s);
        QVERIFY(waitFor([&] { return names(w).contains(u"while-away.txt"_s) && watchOpen() == 1; }));
        // refused: said, with no stream left behind
        control({{u"refuse"_s, true}});
        call(w, "openFolder", u"reports"_s);
        QVERIFY(waitFor([&] { return str(w, "state") == u"refused"_s && watchOpen() == 0; }));
        QVERIFY(shown(w, u"filesRefused"_s));
    }

    void routes_use_the_slug()
    {
        QQuickWindow *w = openFiles();
        QVERIFY(w);
        call(w, "openFolder", u"reports"_s);
        QVERIFY(waitFor([&] { return names(w).contains(u"weekly.md"_s) && watchOpen() == 1; }));
        QSet<QString> paths;
        for (const QJsonValue &v : stats().value(u"files_reqs"_s).toArray())
            paths.insert(v.toObject().value(u"path"_s).toString());
        QVERIFY(paths.contains(u"/api/projects/taos/files"_s));
        QVERIFY(paths.contains(u"/api/projects/taos/files/watch"_s));
        QVERIFY(paths.contains(u"/api/projects/taos/stats"_s));
        for (const QString &p : std::as_const(paths))
            QVERIFY2(!p.contains(u"prj-"_s), qPrintable(p));
    }
};

QTEST_MAIN(TstProjectsFiles)
#include "tst_projects_files.moc"

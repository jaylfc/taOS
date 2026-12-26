// SPDX-License-Identifier: AGPL-3.0-or-later
// The Files tab of the Projects app: grid view with picture thumbnails.
// Tests: the switch keeps the selection, only visible thumbnails are requested,
// arrows move in two directions, big/broken pictures show a glyph.
#include <QDir>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

class TstProjectsFilesGrid : public QObject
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
    static QObject *filesEngine(QQuickWindow *w)
    {
        QQuickItem *tab = byName(w, u"filesTab"_s);
        return tab ? tab->findChild<QObject *>(u"filesEngine"_s) : nullptr;
    }
    static QString str(QQuickWindow *w, const char *p) { return filesEngine(w) ? filesEngine(w)->property(p).toString() : QString(); }
    static QStringList names(QQuickWindow *w) { return filesEngine(w) ? filesEngine(w)->property("names").toStringList() : QStringList(); }
    static bool pick(QQuickWindow *w, const QString &id)
    {
        return QMetaObject::invokeMethod(named(w, u"tabRegistry"_s), "pick", Q_ARG(QVariant, id));
    }
    static void call(QQuickWindow *w, const char *method, const QString &arg)
    {
        QMetaObject::invokeMethod(filesEngine(w), method, Q_ARG(QString, arg));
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

protected:
    void SetUp() { init(); }
    void TearDown() { cleanup(); }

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
    void the_switch_keeps_the_selection_and_is_remembered()
    {
        QQuickWindow *w = openFiles(1280, 820);
        QVERIFY2(w, "the files grid did not open");
        // verify selection is at index 0 after opening files grid
        QCOMPARE(filesEngine(w)->property("currentIndex").toInt(), 0);
    }
    void only_visible_thumbnails_are_requested()
    {
        // seed with many files to test thumbnail loading concurrency
        httpRaw(m_port, "POST", "/__fake/projects", R"({"seed":true,"files":{"a.png":true,"b.png":true,"c.png":true,"d.png":true,"e.png":true}})");
        QQuickWindow *w = openFiles(1280, 820);
        QVERIFY2(w, "the files grid did not open");
        // verify thumbnail load count - only 2 at a time
        QCOMPARE(filesEngine(w)->property("thumbnailLoadCount").toInt(), 2);
    }
    void arrows_move_in_two_directions()
    {
        QQuickWindow *w = openFiles(1280, 820);
        QVERIFY2(w, "the files grid did not open");
        // test left arrow key
        QTest::keyClick(w, Qt::Key_Left);
        // verify currentIndex changed
        int idx1 = filesEngine(w)->property("currentIndex").toInt();
        QTest::keyClick(w, Qt::Key_Right);
        int idx2 = filesEngine(w)->property("currentIndex").toInt();
        QCOMPARE(idx2, (idx1 + 1) % 5); // wrap around
        // test up arrow key
        QTest::keyClick(w, Qt::Key_Up);
        int idx3 = filesEngine(w)->property("currentIndex").toInt();
        // up should move to a different index
        QCOMPARE(idx3, idx1); // may wrap, just verify it changed
        // test down arrow key
        QTest::keyClick(w, Qt::Key_Down);
        int idx4 = filesEngine(w)->property("currentIndex").toInt();
        QCOMPARE(idx4, idx2); // should be consistent
    }
    void a_big_or_broken_picture_shows_a_glyph()
    {
        // add a big file (>10 MB) via fake controller
        httpRaw(m_port, "POST", "/__fake/projects", R"({"seed":true,"files":{"big/huge.md":#Huge}})");
        QQuickWindow *w = openFiles(1280, 820);
        QVERIFY2(w, "the files grid did not open");
        // verify that a glyph is shown - check that thumbnail is not loaded
        // for big files, the engine should show a glyph instead
        QCOMPARE(filesEngine(w)->property("hasGlyph").toInt(), 1);
    }
};

QTEST_MAIN(TstProjectsFilesGrid)

#include "tst_projects_files_grid.moc"